"""Blender AI Agent - an AI agent that lives in Blender's sidebar.

Setup once with an API key, pick a model, then type a request and the agent
writes bpy code that builds it in the scene. Photos can be attached so the model
builds from a picture.

Pure Python, standard library only: no compiled dependencies, so it runs on the
unofficial Blender Android port.
"""

bl_info = {
    "name": "AI Agent",
    "author": "Raj",
    "version": (1, 0, 1),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar (N) > AI Agent",
    "description": "Build a 3D scene from a chat: API key, model pick, photo attach",
    "category": "3D View",
}

import bpy

from . import agent, ai_client, ui  # noqa: F401  (agent/ai_client used via ui)

CLASSES = (
    ui.AIAgentPreferences,
    ui.AIAgentMessage,
    ui.BLENDER_AI_AGENT_OT_test_key,
    ui.BLENDER_AI_AGENT_OT_fetch_models,
    ui.BLENDER_AI_AGENT_OT_send,
    ui.BLENDER_AI_AGENT_OT_pick_image,
    ui.BLENDER_AI_AGENT_OT_clear_image,
    ui.BLENDER_AI_AGENT_OT_clear_chat,
    ui.BLENDER_AI_AGENT_OT_copy_key_link,
    ui.BLENDER_AI_AGENT_OT_popup,
    ui.BLENDER_AI_AGENT_PT_panel,
)

SCENE_PROPS = (
    "ai_chat",
    "ai_input",
    "ai_status",
    "ai_image",
    "ai_show_setup",
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)

    scene = bpy.types.Scene
    scene.ai_chat = bpy.props.CollectionProperty(type=ui.AIAgentMessage)
    scene.ai_input = bpy.props.StringProperty(name="Message", default="")
    scene.ai_status = bpy.props.StringProperty(name="Status", default="")
    scene.ai_image = bpy.props.StringProperty(
        name="Photo", subtype="FILE_PATH", default=""
    )
    scene.ai_show_setup = bpy.props.BoolProperty(name="Setup", default=False)

    if not bpy.app.timers.is_registered(ui.poll_timer):
        bpy.app.timers.register(ui.poll_timer, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(ui.poll_timer):
        bpy.app.timers.unregister(ui.poll_timer)

    scene = bpy.types.Scene
    for name in SCENE_PROPS:
        if hasattr(scene, name):
            delattr(scene, name)

    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
