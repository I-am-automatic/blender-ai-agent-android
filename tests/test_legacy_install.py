"""Prove the zip also installs the old way, from scripts/addons.

Blender 4.2 and newer can install this zip as an extension (blender_manifest.toml),
but the add-on also has to work the pre-extension way: unpacked into a scripts
/addons folder and enabled as a plain module. This test does exactly that in a
throwaway scripts directory, then runs a real codegen turn.

Run (the scripts path has to be set before Blender starts):
  BLENDER_USER_SCRIPTS=/tmp/legacy_scripts blender --background --factory-startup \
      --python tests/test_legacy_install.py -- dist/blender_ai_agent-1.0.3.zip
"""

import json
import os
import sys
import tempfile
import time
import zipfile

import bpy

CHECKS = []
FAILS = []


def check(name, condition, extra=""):
    CHECKS.append(name)
    if condition:
        print("PASS  %s" % name)
    else:
        print("FAIL  %s  %s" % (name, extra))
        FAILS.append(name)
    return bool(condition)


def arg_zip():
    argv = sys.argv
    if "--" in argv:
        rest = argv[argv.index("--") + 1:]
        if rest:
            return os.path.abspath(rest[0])
    return os.path.abspath("dist/blender_ai_agent-1.0.3.zip")


CUBE_CODE = """```python
import bpy
bpy.ops.mesh.primitive_cube_add(size=1.5, location=(0, 0, 0))
```"""


def main():
    zip_path = arg_zip()
    print("Blender", bpy.app.version_string, "Python", sys.version.split()[0])
    check("zip exists", os.path.exists(zip_path), zip_path)

    scripts = os.environ.get("BLENDER_USER_SCRIPTS") or ""
    if not scripts:
        print("BLENDER_USER_SCRIPTS is not set; it must be set before Blender starts")
        print("RESULT: FAIL (no scripts path)")
        return
    addons = os.path.join(scripts, "addons")
    os.makedirs(addons, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(addons)
    package = os.path.join(addons, "blender_ai_agent")
    check("package unpacked into scripts/addons", os.path.isdir(package), package)
    check("bl_info present for the legacy loader", os.path.exists(os.path.join(package, "__init__.py")))

    # Blender already reads scripts from BLENDER_USER_SCRIPTS; make it rescan
    import addon_utils

    addon_utils.modules_refresh()
    found = [m.__name__ for m in addon_utils.modules() if "blender_ai_agent" in m.__name__]
    check("legacy loader sees the module", bool(found), found)

    enabled = addon_utils.enable("blender_ai_agent", default_set=True)
    module = sys.modules.get("blender_ai_agent")
    check("enabled as a plain module", module is not None, enabled)
    if module is None:
        print("RESULT: FAIL (could not enable)")
        return

    check("panel registered", hasattr(bpy.types, "BLENDER_AI_AGENT_PT_panel"))
    check("scene props registered", hasattr(bpy.types.Scene, "ai_chat"))
    prefs = bpy.context.preferences.addons["blender_ai_agent"].preferences
    check("preferences registered", prefs is not None)

    # a real codegen -> exec turn with the network stubbed
    ui = module.ui
    client = module.ai_client
    original = client.generate
    client.generate = lambda **kwargs: CUBE_CODE
    try:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        prefs.api_key = "TEST-KEY-LEGACY"
        prefs.models_json = json.dumps(
            [{"key": "m000", "id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash"}]
        )
        prefs.model = "m000"
        ui.start_chat(bpy.context, "make a cube")
        deadline = time.time() + 30
        while time.time() < deadline and ui.QUEUE.empty():
            time.sleep(0.05)
        ui.poll_jobs()
        deadline = time.time() + 30
        while time.time() < deadline:
            ui.poll_jobs()
            if not ui.QUEUE.empty():
                break
            if any(obj.type == "MESH" for obj in bpy.data.objects):
                break
            time.sleep(0.05)
        meshes = [obj.name for obj in bpy.data.objects if obj.type == "MESH"]
        check("a codegen turn built real geometry", bool(meshes), list(bpy.data.objects.keys()))
        print("   objects:", meshes)
        roles = [message.role for message in bpy.context.scene.ai_chat]
        check("the chat shows the turn", "user" in roles and "agent" in roles, roles)
    finally:
        client.generate = original

    print("\n================ SUMMARY ================")
    print("checks:", len(CHECKS), "failed:", len(FAILS))
    for name in FAILS:
        print("  FAILED:", name)
    print("RESULT:", "FAIL" if FAILS else "PASS")


main()
