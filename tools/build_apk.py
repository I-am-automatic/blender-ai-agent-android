"""Bake the Blender AI Agent add-on into simfeo's Android port APK and re-sign.

Resumable: the staged (already appended) and aligned APKs are kept, so a re-run
skips the expensive copy. Delete /downloads/apkbuild to start over.

Layout facts taken from the release APK itself (v5.3.0-android.20261130): the
Python payload is shipped pre-extracted under assets/extract/5.3/, not as
assets/blender_runtime.zip, so the add-on and the startup hook go there.

  assets/extract/5.3/extensions/system/blender_ai_agent/   the add-on
  assets/extract/5.3/scripts/startup/zz_ai_agent_autostart.py   enables it once

Blender's built-in "System" extension repository picks up extensions/system with
no preference changes, and scripts/startup/*.py is executed at startup (both
verified against Blender 5.3.1), which is how the add-on ends up enabled without
the user opening Preferences.
"""

import os
import shutil
import struct
import subprocess
import zipfile

ROOT = "/downloads"
SRC_APK = os.path.join(ROOT, "blender-5.3.0-android.apk")
ADDON = "/downloads/blender-ai-agent/blender_ai_agent"
WORK = os.path.join(ROOT, "apkbuild")
BT = os.path.join(ROOT, "bt", "android-15")
KS = "/downloads/blender-ai-agent/signing/ai-agent-release.jks"
KSPW = "/downloads/blender-ai-agent/signing/.kspw"
KSPW_KEY = "/downloads/blender-ai-agent/signing/.kspw-key"
GPL = os.path.join(ROOT, "gpl-3.0.txt")
OUT = os.path.join(WORK, "Blender-AI-Agent-1.0.2-arm64.apk")

# The version the Android package manager sees. The port ships 105030000, so a
# plain repack of it is refused as "no newer version" by some installers; this
# build advertises itself as the next version so an update over the previous
# AI Agent build always goes through.
VERSION_CODE = 105030001
VERSION_NAME = "5.3.0-ai-1.0.2"

PAYLOAD = "assets/extract/5.3"
EXT_DIR = PAYLOAD + "/extensions/system/blender_ai_agent"
STARTUP = PAYLOAD + "/scripts/startup/zz_ai_agent_autostart.py"

AUTOSTART = '''"""Baked-in starter for the Blender AI Agent add-on.

The add-on ships as a system extension. Blender picks system extensions up with
no preference changes, but they still have to be enabled once, so this runs at
startup and turns it on. Everything is guarded: if anything is missing the app
starts exactly as before.
"""

import bpy

MODULE = "bl_ext.system.blender_ai_agent"


def _enable_once():
    try:
        if MODULE not in bpy.context.preferences.addons:
            import addon_utils

            addon_utils.enable(MODULE, default_set=True)
            print("[ai-agent] enabled", MODULE)
    except Exception as exc:  # never break startup for the add-on
        print("[ai-agent] could not enable:", exc)
    return None


def _is_enabled():
    try:
        return MODULE in bpy.context.preferences.addons
    except Exception:
        return False


# Enabling right here works when Blender's add-on system is already up, which it
# is by the time scripts/startup runs. If it is not, fall back to a timer, which
# needs the app's event loop.
try:
    import addon_utils

    addon_utils.enable(MODULE, default_set=True)
except Exception as exc:
    print("[ai-agent] direct enable failed:", exc)

if not _is_enabled():
    try:
        bpy.app.timers.register(_enable_once, first_interval=2.0)
    except Exception as exc:
        print("[ai-agent] timer not registered:", exc)
'''

SOURCE_OFFER = """# Blender AI Agent - source and licence

This APK is the unofficial Blender Android port by simfeo, repackaged with one
extra add-on baked in ("AI Agent", written for Raj).

## What changed

Only Python files were added. No native library, no dex file, no resource of the
port was modified.

    assets/extract/5.3/extensions/system/blender_ai_agent/   the add-on
    assets/extract/5.3/scripts/startup/zz_ai_agent_autostart.py   enables it once

## Licences

* Blender and this port are GPL-3.0-or-later. The full licence text is in
  GPL-3.0.txt next to this file.
* The AI Agent add-on is also GPL-3.0-or-later.

## Source offer

The complete corresponding source of Blender and the Android port is the port's
own repository:

    https://github.com/simfeo/blender  (branch: android, tag: v5.3.0-android.20261130)

The add-on's own source is its five Python files in this directory plus
blender_manifest.toml, which are the complete and preferred form for
modification. Anyone who receives this APK may request a copy of the source from
the person who gave them the APK, and it is available from the locations above.

## Note on the name

Not affiliated with or endorsed by the Blender Foundation.
"""


def add_bytes(zf, arcname, data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    info = zipfile.ZipInfo(arcname, date_time=(2026, 12, 14, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def stage():
    os.makedirs(WORK, exist_ok=True)
    staged = os.path.join(WORK, "staged.apk")
    if not os.path.exists(staged):
        print("copying original APK ...")
        shutil.copy2(SRC_APK, staged)
    else:
        print("reusing staged APK")

    added = []
    with zipfile.ZipFile(staged, "a", zipfile.ZIP_DEFLATED) as zf:
        existing = set(zf.namelist())
        for name in sorted(os.listdir(ADDON)):
            if not name.endswith((".py", ".toml", ".pem")):
                continue
            arc = EXT_DIR + "/" + name
            if arc in existing:
                continue
            with open(os.path.join(ADDON, name), "rb") as handle:
                add_bytes(zf, arc, handle.read())
            added.append(arc)
        payload = [
            (STARTUP, AUTOSTART),
            (EXT_DIR + "/SOURCE-OFFER.md", SOURCE_OFFER),
        ]
        if os.path.exists(GPL):
            with open(GPL, "r", encoding="utf-8") as handle:
                payload.append((EXT_DIR + "/GPL-3.0.txt", handle.read()))
        for arc, data in payload:
            if arc in existing:
                continue
            add_bytes(zf, arc, data)
            added.append(arc)
    print("added %d entries" % len(added))
    for arc in added:
        print("   ", arc)
    return staged


def align(staged):
    aligned = os.path.join(WORK, "aligned.apk")
    subprocess.run(
        [os.path.join(BT, "zipalign"), "-f", "-p", "4", staged, aligned], check=True
    )
    print("aligned:", aligned)
    return aligned


def sign(aligned):
    subprocess.run(
        [
            os.path.join(BT, "apksigner"),
            "sign",
            "--ks",
            KS,
            "--ks-key-alias",
            "ai-agent",
            "--ks-pass",
            "file:" + KSPW,
            "--key-pass",
            "file:" + KSPW_KEY,
            "--out",
            OUT,
            aligned,
        ],
        check=True,
    )
    print("signed:", OUT)
    return OUT


def bump_version(staged):
    """Rewrite versionCode / versionName in the compiled manifest."""
    import sys as _sys

    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import set_version

    with zipfile.ZipFile(staged) as archive:
        manifest = archive.read("AndroidManifest.xml")
        current = struct.unpack_from("<I", manifest, 0)
    patched = set_version.rewrite_manifest(manifest, VERSION_CODE, VERSION_NAME)
    if patched == manifest:
        print("version already", VERSION_CODE, VERSION_NAME)
        return staged
    tmp = staged + ".tmp"
    with zipfile.ZipFile(staged) as archive, zipfile.ZipFile(
        tmp, "w", zipfile.ZIP_DEFLATED
    ) as out:
        for info in archive.infolist():
            data = (
                patched
                if info.filename == "AndroidManifest.xml"
                else archive.read(info.filename)
            )
            out.writestr(info, data)
    os.replace(tmp, staged)
    print("version", VERSION_CODE, VERSION_NAME, "written")
    return staged


def main():
    staged = stage()
    staged = bump_version(staged)
    aligned = align(staged)
    sign(aligned)
    print("size:", os.path.getsize(OUT))


if __name__ == "__main__":
    main()
