"""Check the same zip also installs through Blender's Extensions installer.

Run:
  blender --background --factory-startup --python tests/test_extension_install.py -- dist/blender_ai_agent-1.0.0.zip
"""

import os
import sys

import bpy

FAILS = []
MODULE_NAME = [""]


def check(name, condition, extra=""):
    print(("PASS  " if condition else "FAIL  ") + name + ("" if condition else "  " + str(extra)))
    if not condition:
        FAILS.append(name)


def main():
    argv = sys.argv
    zip_path = os.path.abspath(argv[argv.index("--") + 1]) if "--" in argv else ""
    check("zip exists", os.path.exists(zip_path), zip_path)

    props = [p.identifier for p in bpy.ops.extensions.package_install_files.get_rna_type().properties]
    print("package_install_files props:", props)

    repos = list(bpy.context.preferences.extensions.repos)
    for repo in repos:
        print("repo:", repo.module, "|", repo.name, "| remote:", getattr(repo, "use_remote_url", None))
    module_id = next((r.module for r in repos if "user" in (r.module or "")), repos[0].module if repos else "")
    check("found an extension repo", bool(module_id), module_id)
    result = bpy.ops.extensions.package_install_files(
        filepath=zip_path, repo=module_id, enable_on_install=True
    )
    print("package_install_files:", result)
    check("extension install FINISHED", "FINISHED" in result)

    import addon_utils

    addon_utils.modules_refresh()
    # installed as an extension the module name carries the repo prefix
    names = [m.__name__ for m in addon_utils.modules() if m.__name__.endswith("blender_ai_agent")]
    check("module visible to Blender", bool(names), names)
    module = None
    for name in names:
        module = sys.modules.get(name) or addon_utils.enable(name, default_set=True)
        if module is not None:
            MODULE_NAME[0] = name
            break
    if module is None:
        print("known modules:", [m.__name__ for m in addon_utils.modules() if "ai_agent" in m.__name__])
        print("paths:", addon_utils.paths())
    check("module loaded", module is not None)
    if module is not None:
        check("panel registered", hasattr(bpy.types, "BLENDER_AI_AGENT_PT_panel"))
        check("scene props registered", hasattr(bpy.context.scene, "ai_chat"))
        prefs = bpy.context.preferences.addons.get(MODULE_NAME[0])
        check("preferences registered", prefs is not None and prefs.preferences is not None)

    print("\nRESULT: %s" % ("FAIL" if FAILS else "PASS"))


main()
