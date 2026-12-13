"""Sidebar UI, operators, and the background job plumbing.

Every network call runs on a worker thread so the viewport never freezes on a
phone. Results come back through a queue that a Blender timer drains on the main
thread; only the main thread ever touches bpy data.
"""

import json
import os
import queue
import re
import threading
import traceback

import bpy

from . import agent, ai_client, certs

NONE_MODEL = "none"
QUEUE = queue.Queue()
BUSY = False
AISTUDIO_URL = "https://aistudio.google.com/apikey"

_ROLE_LABEL = {
    "user": "You",
    "agent": "Agent",
    "code": "Code",
    "error": "Error",
    "info": "Info",
}


def prefs(context=None):
    context = context or bpy.context
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def wrap(text, width=30):
    """Split chat text into short lines the narrow phone sidebar can show."""
    out = []
    for raw_line in (text or "").splitlines() or [""]:
        if not raw_line.strip():
            out.append(" ")
            continue
        out.extend(_wrap_line(raw_line, width))
    return out


def _wrap_line(line, width):
    if len(line) <= width:
        return [line]
    words = line.split(" ")
    lines, current = [], ""
    for word in words:
        while len(word) > width:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:width])
            word = word[width:]
        candidate = (current + " " + word).strip()
        if len(candidate) <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


# Model families that are not a good first pick for chat-driven modelling:
# lite/mini are weak, preview/exp are unstable, live is the realtime audio API
# (no generateContent), and the rest are not text-in/text-out chat models.
NOT_A_DEFAULT = (
    "lite", "-mini", "8b", "2b", "4b", "exp", "preview", "thinking", "image",
    "live", "tts", "audio", "embedding", "aqa", "learnlm", "gemma", "vision",
)


def model_version(model_id):
    """The version numbers in a model id, so 2.5 beats 2.0."""
    numbers = []
    for piece in re.findall(r"\d+(?:\.\d+)?", model_id or ""):
        try:
            numbers.append(float(piece))
        except ValueError:
            pass
    return tuple(numbers)


def model_rank(model_id):
    """Lower is better: a general flash model first, then the rest."""
    mid = (model_id or "").lower()
    if "flash" in mid and not any(tag in mid for tag in NOT_A_DEFAULT):
        return 0
    if "flash" in mid:
        return 1
    if "pro" in mid:
        return 2
    return 3


def ordered_models(entries):
    """Best default first: rank, then newest version, then the id."""
    return sorted(
        entries,
        key=lambda entry: (
            model_rank(entry.get("id", "")),
            tuple(-number for number in model_version(entry.get("id", ""))),
            entry.get("id", ""),
        ),
    )


def keyed_models(entries, keep_id=None):
    """Sort the live list best-first and give each entry a stable short key.

    Blender keeps dynamic enum items sorted by identifier, not by the order
    items() returns them, and it resets the enum to the first item whenever the
    list changes. So the identifier carries the ranking: "m000" is the model
    the app auto-picks, whatever the provider calls it. The real model id stays
    in models_json, and keep_id keeps the user's current choice across a
    refresh.
    """
    ranked = []
    for position, entry in enumerate(ordered_models(entries)):
        model_id = entry.get("id") or ""
        if not model_id:
            continue
        ranked.append(
            {
                "key": "m%03d" % position,
                "id": model_id,
                "label": entry.get("label") or model_id,
                "desc": entry.get("desc") or "",
            }
        )
    if keep_id:
        for entry in ranked:
            if entry["id"] == keep_id:
                return ranked, entry["key"]
    return ranked, (ranked[0]["key"] if ranked else NONE_MODEL)


def model_items(self, context):
    """Items for the model dropdown, keyed so the best model sorts first."""
    items = []
    try:
        current = prefs(context)
        stored = json.loads(current.models_json or "[]") if current else []
    except Exception:
        stored = []
    for entry in stored:
        if not entry.get("key"):
            continue
        items.append((entry["key"], entry.get("label") or entry["id"], entry.get("desc") or ""))
    if not items:
        items.append((NONE_MODEL, "(test your key first)", ""))
    return items


def active_model(current=None):
    """The real model id behind the dropdown key."""
    current = current or prefs()
    key = current.model or ""
    try:
        stored = json.loads(current.models_json or "[]")
    except Exception:
        stored = []
    for entry in stored:
        if entry.get("key") == key:
            return entry.get("id") or ""
    for entry in stored:
        if entry.get("id") == key:
            return key
    return ""


def active_model_label(current=None):
    current = current or prefs()
    model_id = active_model(current)
    try:
        stored = json.loads(current.models_json or "[]")
    except Exception:
        stored = []
    for entry in stored:
        if entry.get("id") == model_id:
            return entry.get("label") or model_id
    return model_id


# --------------------------------------------------------------------------- #
# preferences
# --------------------------------------------------------------------------- #

class AIAgentPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    provider: bpy.props.EnumProperty(
        name="Provider",
        items=(
            ("gemini", "Gemini (Google AI Studio)", "free key from Google AI Studio"),
            ("openai", "OpenAI-compatible", "any /chat/completions endpoint"),
        ),
        default="gemini",
    )
    api_key: bpy.props.StringProperty(name="API key", subtype="PASSWORD", default="")
    base_url: bpy.props.StringProperty(name="Base URL", default="")
    model: bpy.props.EnumProperty(name="Model", items=model_items)
    models_json: bpy.props.StringProperty(default="[]", options={"HIDDEN"})


# --------------------------------------------------------------------------- #
# scene data
# --------------------------------------------------------------------------- #

class AIAgentMessage(bpy.types.PropertyGroup):
    role: bpy.props.StringProperty(default="agent")
    text: bpy.props.StringProperty(default="")


def add_message(scene, role, text):
    message = scene.ai_chat.add()
    message.role = role
    message.text = text or ""
    while len(scene.ai_chat) > 120:
        scene.ai_chat.remove(0)


def history_for(scene, limit=agent.MAX_HISTORY):
    pairs = []
    for message in scene.ai_chat:
        if message.role == "user":
            pairs.append(("user", message.text))
        elif message.role == "agent":
            pairs.append(("assistant", message.text))
    return pairs[-limit:]


# --------------------------------------------------------------------------- #
# background jobs
# --------------------------------------------------------------------------- #

def start_job(kind, work, state=None):
    global BUSY
    BUSY = True

    def runner():
        try:
            QUEUE.put((kind, True, work(), state))
        except ai_client.ApiError as exc:
            QUEUE.put((kind, False, exc.friendly(), state))
        except Exception:
            QUEUE.put(
                (kind, False, "Add-on error: " + agent.short_error(traceback.format_exc()), state)
            )

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()


def is_busy():
    return BUSY


def _redraw():
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type in ("VIEW_3D", "PREFERENCES"):
                    area.tag_redraw()
    except Exception:
        pass


def poll_jobs():
    """Main-thread drain of finished jobs. Safe to call with no window."""
    global BUSY
    changed = False
    while True:
        try:
            kind, ok, payload, state = QUEUE.get_nowait()
        except queue.Empty:
            break
        changed = True
        BUSY = False
        try:
            _handle(kind, ok, payload, state)
        except Exception:
            traceback.print_exc()
    if changed:
        _redraw()
    return changed


def _handle(kind, ok, payload, state=None):
    scene = bpy.context.scene
    current = prefs()

    if kind == "test_key":
        if ok:
            scene.ai_status = "Key works. %d models found. Certs: %s." % (
                int(payload),
                certs.describe(),
            )
            add_message(scene, "info", scene.ai_status)
            _start_model_fetch()
        else:
            scene.ai_status = str(payload)
            add_message(scene, "error", str(payload))
        return

    if kind == "models":
        if ok:
            keep = active_model(current)
            entries, key = keyed_models(payload, keep_id=keep)
            current.models_json = json.dumps(entries)
            current.model = key
            picked = active_model(current)
            scene.ai_status = "%d models found. Using %s - change it below." % (
                len(entries),
                picked,
            )
            add_message(scene, "info", "Model set to %s." % picked)
            _save_prefs()
        else:
            scene.ai_status = str(payload)
            add_message(scene, "error", str(payload))
        return

    if kind == "chat_reply":
        if not ok:
            add_message(scene, "error", str(payload))
            scene.ai_status = "Request failed."
            return
        done, result, retry = agent.after_reply(state, payload)
        if not done:
            add_message(
                scene, "info", "First attempt failed. Asking the model to fix it..."
            )
            scene.ai_status = "Asking the model to fix the code..."
            _run_chat_call(state, retry, None)
            return
        add_message(scene, "agent", result.get("reply") or "(empty reply)")
        if result.get("code"):
            add_message(scene, "code", result["code"])
        if not result.get("ok"):
            add_message(scene, "error", result.get("error") or "code fail hua")
        scene.ai_status = "Done." if result.get("ok") else "Failed, see below."
        return


def _default_model(ids):
    """The best pick from the live list, by the same order the menu uses."""
    ranked = ordered_models([{"id": model_id} for model_id in ids])
    return ranked[0]["id"] if ranked else NONE_MODEL


def _start_model_fetch():
    current = prefs()
    provider, key, base = current.provider, current.api_key, current.base_url
    bpy.context.scene.ai_status = "Fetching the model list..."
    start_job("models", lambda: ai_client.list_models(provider, key, base))


def _save_prefs():
    try:
        bpy.ops.wm.save_userpref()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# chat turn
# --------------------------------------------------------------------------- #

def start_chat(context, text, image_path=None):
    """Kick off one chat turn. The photo and the scene work stay on this thread."""
    scene = context.scene
    state = agent.begin_turn(text, image_path)
    state["history"] = history_for(scene)
    state["system"] = agent.build_system_prompt()
    add_message(scene, "user", text + ("\n[photo attached]" if image_path else ""))
    scene.ai_status = "Thinking..."
    _run_chat_call(state, text, state["image"])


def _run_chat_call(state, prompt, image):
    """One network hop on a worker thread. No bpy in here."""
    current = prefs()
    provider, key, model, base = (
        current.provider,
        current.api_key,
        active_model(current),
        current.base_url,
    )
    history = state.get("history") or []
    system = state.get("system") or ""

    def call():
        return ai_client.generate(
            provider=provider,
            api_key=key,
            model=model,
            system=system,
            history=history,
            user_text=prompt,
            image=image,
            base_url=base,
        )

    start_job("chat_reply", call, state)


# --------------------------------------------------------------------------- #
# operators
# --------------------------------------------------------------------------- #

class BLENDER_AI_AGENT_OT_test_key(bpy.types.Operator):
    bl_idname = "blender_ai_agent.test_key"
    bl_label = "Test key"
    bl_description = "Check the key with the provider, then fetch the model list"

    def execute(self, context):
        current = prefs(context)
        if not (current.api_key or "").strip():
            self.report({"WARNING"}, "Enter an API key first")
            return {"CANCELLED"}
        if is_busy():
            self.report({"WARNING"}, "A request is already running")
            return {"CANCELLED"}
        provider, key, base = current.provider, current.api_key, current.base_url
        context.scene.ai_status = "Checking the key..."
        start_job("test_key", lambda: ai_client.test_key(provider, key, base))
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_fetch_models(bpy.types.Operator):
    bl_idname = "blender_ai_agent.fetch_models"
    bl_label = "Fetch model list"
    bl_description = "Fetch the real model list from the provider"

    def execute(self, context):
        current = prefs(context)
        if not (current.api_key or "").strip():
            self.report({"WARNING"}, "Enter an API key first")
            return {"CANCELLED"}
        if is_busy():
            self.report({"WARNING"}, "A request is already running")
            return {"CANCELLED"}
        _start_model_fetch()
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_send(bpy.types.Operator):
    bl_idname = "blender_ai_agent.send"
    bl_label = "Send"
    bl_description = "Send the message to the AI and build it in the scene"

    def execute(self, context):
        scene = context.scene
        current = prefs(context)
        text = (scene.ai_input or "").strip()
        if not text:
            self.report({"WARNING"}, "Type something first")
            return {"CANCELLED"}
        if is_busy():
            self.report({"WARNING"}, "The previous request is still running")
            return {"CANCELLED"}
        if not (current.api_key or "").strip() or active_model(current) in ("", NONE_MODEL):
            self.report({"WARNING"}, "Test your key and pick a model first")
            return {"CANCELLED"}
        image_path = bpy.path.abspath(scene.ai_image) if scene.ai_image else None
        if image_path and not os.path.exists(image_path):
            self.report({"WARNING"}, "Photo path not found")
            return {"CANCELLED"}
        scene.ai_input = ""
        start_chat(context, text, image_path)
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_pick_image(bpy.types.Operator):
    bl_idname = "blender_ai_agent.pick_image"
    bl_label = "Attach photo"
    bl_description = "Pick a photo from the device"

    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(
        default="*.png;*.jpg;*.jpeg;*.webp;*.heic;*.heif;*.bmp",
        options={"HIDDEN"},
    )

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not self.filepath:
            return {"CANCELLED"}
        context.scene.ai_image = bpy.path.abspath(self.filepath)
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_clear_image(bpy.types.Operator):
    bl_idname = "blender_ai_agent.clear_image"
    bl_label = "Remove photo"

    def execute(self, context):
        context.scene.ai_image = ""
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_clear_chat(bpy.types.Operator):
    bl_idname = "blender_ai_agent.clear_chat"
    bl_label = "Clear chat"

    def execute(self, context):
        context.scene.ai_chat.clear()
        context.scene.ai_status = ""
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_copy_key_link(bpy.types.Operator):
    bl_idname = "blender_ai_agent.copy_key_link"
    bl_label = "Where to get a key"
    bl_description = "Copy the AI Studio link to the clipboard"

    def execute(self, context):
        context.window_manager.clipboard = AISTUDIO_URL
        self.report({"INFO"}, "Link copied: " + AISTUDIO_URL)
        return {"FINISHED"}


class BLENDER_AI_AGENT_OT_popup(bpy.types.Operator):
    bl_idname = "blender_ai_agent.popup"
    bl_label = "Open chat"
    bl_description = "Open the chat in its own popup window"

    def execute(self, context):
        try:
            bpy.ops.wm.call_panel(name="BLENDER_AI_AGENT_PT_panel")
        except Exception:
            self.report({"INFO"}, "Open the 'AI Agent' tab in the sidebar (press N)")
            return {"CANCELLED"}
        return {"FINISHED"}


# --------------------------------------------------------------------------- #
# panel
# --------------------------------------------------------------------------- #

def _draw_setup(layout, current):
    box = layout.box()
    box.label(text="Setup", icon="PREFERENCES")
    box.prop(current, "provider", text="")
    if current.provider == "openai":
        box.prop(current, "base_url", text="Base URL")
        box.label(text="Example: https://api.openai.com/v1")
    box.prop(current, "api_key", text="Key")
    row = box.row()
    row.scale_y = 1.3
    row.operator("blender_ai_agent.copy_key_link", text="Where to get a key", icon="URL")
    row = box.row()
    row.scale_y = 1.7
    row.operator("blender_ai_agent.test_key", text="Test key", icon="CHECKMARK")
    box.separator()
    box.label(text="Model (text and photos)", icon="VIEWZOOM")
    box.prop(current, "model", text="")
    row = box.row()
    row.scale_y = 1.4
    row.operator("blender_ai_agent.fetch_models", text="Refresh model list", icon="FILE_REFRESH")
    if active_model(current) in ("", NONE_MODEL):
        box.label(text="Test your key, then pick a model.", icon="INFO")
    box.label(text="Certificates: " + certs.describe(), icon="LOCKED")


class BLENDER_AI_AGENT_PT_panel(bpy.types.Panel):
    bl_label = "AI Agent"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AI Agent"

    def draw(self, context):
        layout = self.layout
        layout.scale_y = 1.2
        scene = context.scene
        current = prefs(context)
        if current is None:
            layout.label(text="The add-on did not load properly.")
            return

        setup_needed = not (current.api_key or "").strip() or active_model(current) in (
            "",
            NONE_MODEL,
        )

        if setup_needed:
            layout.label(text="First run: enter your API key", icon="LOCKED")
            _draw_setup(layout, current)
            if scene.ai_status:
                box = layout.box()
                for line in wrap(scene.ai_status):
                    box.label(text=line)
            return

        head = layout.box()
        head.label(text="Model: " + str(active_model(current) or "none yet"), icon="OUTLINER_OB_LIGHT")
        if scene.ai_status:
            for line in wrap(scene.ai_status):
                head.label(text=line)

        chat = layout.box()
        if not len(scene.ai_chat):
            chat.label(text="Type something, e.g.:")
            chat.label(text='"make a chair"')
            chat.label(text='"build a house like this photo"')
        else:
            for message in list(scene.ai_chat)[-10:]:
                cell = chat.box()
                cell.label(text=_ROLE_LABEL.get(message.role, "Agent"))
                for line in wrap(message.text):
                    cell.label(text=line)

        entry = layout.box()
        entry.label(text="New request:")
        entry.prop(scene, "ai_input", text="")
        row = entry.row()
        row.scale_y = 1.8
        row.operator("blender_ai_agent.send", text="Send", icon="PLAY")

        row = entry.row(align=True)
        row.scale_y = 1.4
        if scene.ai_image:
            row.operator("blender_ai_agent.pick_image", text="Change photo", icon="IMAGE_DATA")
            row.operator("blender_ai_agent.clear_image", text="", icon="X")
        else:
            row.operator("blender_ai_agent.pick_image", text="Attach photo", icon="IMAGE_DATA")
        if scene.ai_image:
            entry.label(text="Photo: " + os.path.basename(scene.ai_image), icon="IMAGE_REFERENCE")
            entry.prop(scene, "ai_image", text="")

        row = entry.row(align=True)
        row.scale_y = 1.2
        row.operator("blender_ai_agent.clear_chat", text="Clear chat", icon="TRASH")
        row.operator("blender_ai_agent.popup", text="Popup", icon="WINDOW")

        if scene.ai_show_setup:
            _draw_setup(layout, current)
        row = layout.row()
        row.scale_y = 1.2
        row.prop(
            scene,
            "ai_show_setup",
            text="Change key / model",
            icon="TRIA_DOWN" if scene.ai_show_setup else "TRIA_RIGHT",
        )


# --------------------------------------------------------------------------- #
# timer
# --------------------------------------------------------------------------- #

def poll_timer():
    try:
        poll_jobs()
    except Exception:
        traceback.print_exc()
    return 0.3
