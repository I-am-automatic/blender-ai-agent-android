"""Rewrite versionCode and versionName in a compiled AndroidManifest.xml.

The APK this project repacks is prebuilt, so its manifest is binary XML, not
source. Rebuilding it with aapt2 or apktool would mean regenerating the whole
resources.arsc of a 310 MB app, which is far more risk than a version bump is
worth. Instead this edits the binary XML directly:

* the string pool is re-encoded with one extra string appended (the new
  versionName), and every chunk size is recomputed
* the two attributes on <manifest> are updated in place: versionCode (an int)
  and versionName (a string pool index)

Everything else in the manifest, and every other entry in the APK, is left
byte-for-byte alone.

Usage:
    python3 set_version.py IN.apk OUT.apk 105030001 5.3.0-ai-1.0.2
"""

import struct
import sys
import zipfile

ATTR_VERSION_CODE = 0x0101021B
ATTR_VERSION_NAME = 0x0101021C

CHUNK_STRING_POOL = 0x0001
CHUNK_XML = 0x0003
CHUNK_START_ELEMENT = 0x0102

TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10


def _chunks(data, start):
    """Yield (offset, type, header_size, size) for each chunk from start."""
    offset = start
    while offset + 8 <= len(data):
        chunk_type, header_size, size = struct.unpack_from("<HHI", data, offset)
        if size < 8:
            break
        yield offset, chunk_type, header_size, size
        offset += size


def _read_pool(data, offset, header_size):
    string_count, style_count, flags, strings_start, styles_start = struct.unpack_from(
        "<IIIII", data, offset + 8
    )
    offsets = struct.unpack_from("<%dI" % string_count, data, offset + header_size)
    base = offset + strings_start
    strings = []
    for string_offset in offsets:
        position = base + string_offset
        length = struct.unpack_from("<H", data, position)[0]
        position += 2
        if length & 0x8000:
            length = ((length & 0x7FFF) << 16) | struct.unpack_from("<H", data, position)[0]
            position += 2
        if flags & 0x0100:  # UTF-8 pool
            raw = data[position:position + length]
            strings.append(raw.decode("utf-8", "replace"))
        else:
            raw = data[position:position + length * 2]
            strings.append(raw.decode("utf-16-le", "replace"))
    return strings, flags, string_count, style_count, styles_start


def _build_pool(strings, utf8=False):
    # aapt writes headerSize = 28 (the fixed part only); the offset array that
    # follows is located by headerSize, and stringsStart points past it. Match
    # that exactly, because readers use headerSize as the offset base.
    header_size = 28
    strings_start = 28 + 4 * len(strings)
    data = bytearray()
    offsets = []
    for text in strings:
        offsets.append(len(data))
        if utf8:
            raw = text.encode("utf-8")
            if len(raw) > 0x7F:
                data += struct.pack("<BB", 0x80 | (len(raw) >> 8), len(raw) & 0xFF)
            else:
                data += struct.pack("<B", len(raw))
            data += raw + b"\x00"
        else:
            raw = text.encode("utf-16-le")
            count = len(text)
            if count < 0x8000:
                data += struct.pack("<H", count)
            else:
                data += struct.pack("<HH", 0x8000 | (count >> 16), count & 0xFFFF)
            data += raw + b"\x00\x00"
    while len(data) % 4:
        data += b"\x00"
    size = strings_start + len(data)
    header = struct.pack("<HHI", CHUNK_STRING_POOL, header_size, size)
    header += struct.pack(
        "<IIIII", len(strings), 0, 0x0100 if utf8 else 0, strings_start, 0
    )
    header += struct.pack("<%dI" % len(offsets), *offsets)
    return header + bytes(data)


def rewrite_manifest(manifest, version_code, version_name):
    xml_type, xml_header, xml_size = struct.unpack_from("<HHI", manifest, 0)
    assert xml_type == CHUNK_XML, "not a binary XML file"
    assert xml_size == len(manifest), (xml_size, len(manifest))

    pool_offset = xml_header
    pool_type = struct.unpack_from("<H", manifest, pool_offset)[0]
    assert pool_type == CHUNK_STRING_POOL, "manifest does not start with a string pool"

    strings, flags, count, style_count, styles_start = _read_pool(
        manifest, pool_offset, struct.unpack_from("<H", manifest, pool_offset + 2)[0]
    )
    assert style_count == 0, "styled string pools are not supported"
    assert styles_start == 0, "styled string pools are not supported"
    old_name_index = None
    for index, text in enumerate(strings):
        if text == version_name:
            old_name_index = index
    if old_name_index is None:
        strings.append(version_name)
        name_index2 = len(strings) - 1
    else:
        name_index2 = old_name_index
    new_pool = _build_pool(strings, utf8=bool(flags & 0x0100))

    pool_size = struct.unpack_from("<I", manifest, pool_offset + 4)[0]
    rest = bytearray(manifest[pool_offset + pool_size:])

    patched = 0
    for offset, chunk_type, header_size, size in _chunks(rest, 0):
        if chunk_type != CHUNK_START_ELEMENT:
            continue
        # ResXMLTree_attrExt starts after the 16-byte node header, and its
        # attributeStart offset is measured from there, not from the chunk.
        attribute_start, attribute_size, attribute_count = struct.unpack_from(
            "<HHH", rest, offset + 24
        )
        for index in range(attribute_count):
            attr = offset + 16 + attribute_start + index * attribute_size
            name_index = struct.unpack_from("<I", rest, attr + 4)[0]
            if name_index >= len(strings):
                continue
            attribute = strings[name_index]
            data_type = rest[attr + 15]
            if attribute == "versionCode":
                struct.pack_into("<I", rest, attr + 16, version_code)
                patched += 1
            elif attribute == "versionName":
                if data_type != TYPE_STRING:
                    raise SystemExit("versionName is not a string attribute")
                struct.pack_into("<I", rest, attr + 8, name_index2)  # rawValue
                struct.pack_into("<I", rest, attr + 16, name_index2)  # typed data
                patched += 1
    if patched < 2:
        raise SystemExit("could not find both manifest attributes (found %d)" % patched)

    total = 8 + len(new_pool) + len(rest)
    header = struct.pack("<HHI", CHUNK_XML, xml_header, total)
    return header + new_pool + bytes(rest)


def main():
    source, target, code, name = sys.argv[1:5]
    with zipfile.ZipFile(source) as archive:
        manifest = archive.read("AndroidManifest.xml")
    patched = rewrite_manifest(manifest, int(code), name)
    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(
        target, "w", zipfile.ZIP_DEFLATED
    ) as out:
        for info in archive.infolist():
            if info.filename == "AndroidManifest.xml":
                out.writestr(info, patched)
            else:
                out.writestr(info, archive.read(info.filename))
    print("wrote", target)
    print("manifest", len(manifest), "->", len(patched), "bytes")
    print("versionCode", code, "versionName", name)


if __name__ == "__main__":
    main()
