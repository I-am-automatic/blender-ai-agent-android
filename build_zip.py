"""Build the installable add-on zip.

Usage: python3 build_zip.py [version]
Writes dist/blender_ai_agent-<version>.zip with the package folder at the root,
which is what Blender's "Install from Disk" expects for a legacy add-on and also
what the Extensions installer accepts (single top-level folder + manifest).
"""

import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
PACKAGE = "blender_ai_agent"
SRC = os.path.join(ROOT, PACKAGE)

SKIP_DIRS = {"__pycache__", ".git", "tests", "dist"}
SKIP_EXT = {".pyc", ".pyo"}


def collect():
    entries = []
    for dirpath, dirnames, filenames in os.walk(SRC):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for filename in sorted(filenames):
            if os.path.splitext(filename)[1] in SKIP_EXT:
                continue
            full = os.path.join(dirpath, filename)
            entries.append((full, os.path.relpath(full, ROOT)))
    entries.sort(key=lambda item: (not item[1].endswith("__init__.py"), item[1]))
    return entries


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "1.0.0"
    out_dir = os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "%s-%s.zip" % (PACKAGE, version))
    entries = collect()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for full, arcname in entries:
            archive.write(full, arcname)
    print(out)
    print("bytes:", os.path.getsize(out))
    for _, arcname in entries:
        print("  ", arcname)


if __name__ == "__main__":
    main()
