"""Take real UI screenshots of the add-on panel.

Run inside a virtual display:
  xvfb-run -a -s "-screen 0 760x1500x24" blender --factory-startup \
      --window-geometry 0 0 740 1480 --python tests/ui_shots.py -- dist/...zip

The model is stubbed so no API key or quota is used. Everything else is real:
the installed add-on, its panel, the chat, the code display, and the object the
executed code builds in the viewport.
"""

import json
import os
import subprocess
import sys
import traceback

import bpy

OUT = "/downloads/shots"
STATE = {"module": None, "turns": 0, "done": False}

CUBE_CODE = """Building a cube with a light bevel.
```python
import bpy
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
obj = bpy.context.active_object
obj.name = "AI_Cube"
mod = obj.modifiers.new("Bevel", 'BEVEL')
mod.width = 0.08
mod.segments = 3
```
"""

RED_CODE = """Adding a red material to the same cube.
```python
import bpy
obj = bpy.data.objects.get("AI_Cube")
mat = bpy.data.materials.new("AI_Red")
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
bsdf.inputs["Base Color"].default_value = (0.8, 0.05, 0.05, 1.0)
obj.data.materials.append(mat)
obj.select_set(True)
```
"""


def later(delay, fn):
    bpy.app.timers.register(fn, first_interval=delay)


def xdo(*args):
    try:
        subprocess.run(["xdotool"] + [str(a) for a in args], timeout=10)
    except Exception as exc:
        print("xdotool failed:", args, repr(exc))


def find_area():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                return window, area
    return None, None


def shot(name):
    path = os.path.join(OUT, name)
    try:
        bpy.ops.screen.screenshot(filepath=path)
        print("SHOT", path, os.path.getsize(path))
    except Exception as exc:
        print("SHOT FAILED", name, repr(exc))


def frame_scene():
    window, area = find_area()
    if area is None:
        return
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    if region is None:
        return
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.object.select_all(action="SELECT")
            bpy.ops.view3d.view_selected()
    except Exception as exc:
        print("frame_scene:", repr(exc))


# --------------------------------------------------------------------------- #

def step_open():
    xdo("mousemove", 120, 200, "click", 1)          # dismiss the splash
    window, area = find_area()
    if area is not None:
        area.spaces[0].show_region_ui = True
        area.spaces[0].shading.type = "MATERIAL"
        area.tag_redraw()
    later(1.0, step_popup)


def step_popup():
    open_popup()
    later(1.5, shoot_setup)


def open_popup():
    """Show the panel as the floating popup a phone user gets."""
    window, area = find_area()
    if area is None:
        return
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    try:
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.call_panel(name="BLENDER_AI_AGENT_PT_panel")
        print("popup opened")
    except Exception as exc:
        print("popup failed:", repr(exc))


def shoot_setup():
    shot("01-first-run-setup.png")
    later(0.5, step_prepare_chat)


def step_prepare_chat():
    module = STATE["module"]
    prefs = bpy.context.preferences.addons["blender_ai_agent"].preferences
    prefs.api_key = "AIza-DEMO-KEY-NOT-A-REAL-KEY"
    prefs.models_json = json.dumps(
        [
            {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "desc": ""},
            {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "desc": ""},
            {"id": "gemini-2.0-flash", "label": "Gemini 2.0 Flash", "desc": ""},
        ]
    )
    prefs.model = "gemini-2.5-flash"
    prefs.provider = "gemini"

    replies = {"n": 0}

    def fake_generate(**kwargs):
        replies["n"] += 1
        return CUBE_CODE if replies["n"] == 1 else RED_CODE

    module.ai_client.generate = fake_generate
    module.ui.start_chat(bpy.context, "make a cube with a bevel")
    later(0.3, wait_for_turn)


def wait_for_turn():
    module = STATE["module"]
    try:
        module.ui.poll_jobs()
        busy = module.ui.is_busy() or not module.ui.QUEUE.empty()
    except Exception:
        busy = False
        traceback.print_exc()
    if busy:
        later(0.2, wait_for_turn)
        return
    if STATE["turns"] == 0:
        STATE["turns"] = 1
        frame_scene()
        module.ui.start_chat(bpy.context, "now make it red")
        later(0.3, wait_for_turn)
        return
    frame_scene()
    later(1.5, shoot_chat)


def shoot_chat():
    open_popup()
    later(1.0, shoot_chat_now)


def shoot_chat_now():
    shot("02-chat-panel.png")
    later(0.4, finish)


def finish():
    if STATE["done"]:
        return
    STATE["done"] = True
    print("done")
    bpy.ops.wm.quit_blender()


def main():
    argv = sys.argv
    zip_path = os.path.abspath(argv[argv.index("--") + 1])
    os.makedirs(OUT, exist_ok=True)
    print("window:", bpy.context.window)
    print("install:", bpy.ops.preferences.addon_install(filepath=zip_path, enable_on_install=True))
    STATE["module"] = sys.modules.get("blender_ai_agent")
    print("module:", STATE["module"])
    later(45.0, finish)      # failsafe so a stuck run still exits
    later(1.0, step_open)


try:
    main()
except Exception:
    traceback.print_exc()
