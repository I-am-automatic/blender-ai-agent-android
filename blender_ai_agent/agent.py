"""The agent itself: prompt building, code extraction, sandboxed exec, retry.

``process()`` is the whole pipeline and takes the model call as a parameter, so
it can be driven with a stub in a headless test without touching the network.
"""

import builtins as _builtins
import os
import re
import tempfile
import traceback

import bpy
import math
import mathutils

MAX_HISTORY = 8

SYSTEM_PROMPT = """You are an AI agent living inside Blender, controlled from a
small chat panel on an Android phone. The user types what they want in the 3D
scene, and you answer with Python that builds it.

Rules for every answer:
1. First one or two short sentences in plain English saying what you will
   build. Keep it under 25 words.
2. Then exactly one Python code block in ``` fences.
3. The code must run top to bottom (no main(), no input()), must use only bpy,
   math and mathutils, and must create or change real objects in the current
   scene. Do not save files, do not open windows, do not use the internet.
4. Keep it small: under 60 lines. Use primitives, modifiers, materials and
   simple bmesh where needed. Assume Blender 5.x API.
5. Place new objects at the 3D cursor or at the origin, and give them clear
   names. Select the last created object.
6. If the user asks something that cannot be done with bpy, say so in plain
   English and give no code block.
"""


# --------------------------------------------------------------------------- #
# prompt
# --------------------------------------------------------------------------- #

def scene_context():
    scene = bpy.context.scene
    objects = list(scene.objects)
    names = ", ".join(obj.name for obj in objects[:12]) or "none"
    return (
        "Scene facts: %d objects (%s). Active object: %s. Cursor at %s. "
        "Blender %s."
        % (
            len(objects),
            names,
            getattr(bpy.context.view_layer.objects, "active", None).name
            if getattr(bpy.context.view_layer.objects, "active", None)
            else "none",
            tuple(round(v, 2) for v in scene.cursor.location),
            bpy.app.version_string,
        )
    )


def build_system_prompt():
    try:
        context = scene_context()
    except Exception:
        context = ""
    return SYSTEM_PROMPT + ("\n" + context if context else "")


# --------------------------------------------------------------------------- #
# code extraction
# --------------------------------------------------------------------------- #

_FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


def extract_code(reply):
    """Split a reply into (prose, code). ``code`` is "" when there is none."""
    match = _FENCE.search(reply or "")
    if not match:
        return (reply or "").strip(), ""
    code = match.group(1).strip()
    prose = ((reply or "")[: match.start()] + " " + (reply or "")[match.end() :]).strip()
    return prose, code


# --------------------------------------------------------------------------- #
# sandboxed execution
# --------------------------------------------------------------------------- #

_ALLOWED_MODULES = {"bpy", "math", "mathutils", "random", "bmesh"}

_SAFE_NAMES = (
    "abs all any bool bytes callable chr dict divmod enumerate filter float format "
    "getattr hasattr hash int isinstance iter len list map max min next object ord "
    "print range repr reversed round set setattr slice sorted str sum tuple type zip "
    "True False None Exception ValueError TypeError KeyError IndexError RuntimeError "
    "AttributeError ZeroDivisionError StopIteration"
).split()

_SAFE_BUILTINS = {
    name: getattr(_builtins, name)
    for name in _SAFE_NAMES
    if hasattr(_builtins, name)
}


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = (name or "").split(".")[0]
    if root not in _ALLOWED_MODULES:
        raise ImportError("'%s' is not allowed in this add-on" % name)
    return __import__(name, globals, locals, fromlist, level)


_SAFE_BUILTINS["__import__"] = _safe_import


def make_namespace():
    return {
        "__builtins__": _SAFE_BUILTINS,
        "__name__": "ai_agent",
        "bpy": bpy,
        "math": math,
        "mathutils": mathutils,
        "Vector": mathutils.Vector,
        "Matrix": mathutils.Matrix,
        "Euler": mathutils.Euler,
        "Quaternion": mathutils.Quaternion,
    }


def _clean_code(code):
    """Drop the parts of a script that only make sense as a standalone file."""
    lines = []
    for line in (code or "").splitlines():
        stripped = line.strip()
        if stripped in ("import bpy", "from bpy import *"):
            continue
        if stripped.startswith("import bpy  #"):
            continue
        lines.append(line)
    return "\n".join(lines).strip("\n")


def _remove_created(before):
    """Undo a failed attempt so a broken try leaves no junk objects behind."""
    for name in list(bpy.data.objects.keys()):
        if name in before:
            continue
        obj = bpy.data.objects.get(name)
        if obj is None:
            continue
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass


def run_code(code):
    """Execute generated code in Blender's context.

    Returns ``(ok, error, created_names)``. Never raises. A failed attempt is
    rolled back: objects it managed to create are removed again.
    """
    before = set(bpy.data.objects.keys())
    namespace = make_namespace()
    try:
        exec(compile(_clean_code(code), "<ai_agent>", "exec"), namespace)
        # A model that wrapped everything in main() without calling it.
        if set(bpy.data.objects.keys()) == before and callable(namespace.get("main")):
            namespace["main"]()
    except Exception:
        error = traceback.format_exc()
        _remove_created(before)
        return False, error, []

    created = [name for name in bpy.data.objects.keys() if name not in before]
    return True, "", created


def short_error(error_text):
    """Last line of a traceback, trimmed for the chat panel."""
    lines = [line.strip() for line in (error_text or "").splitlines() if line.strip()]
    if not lines:
        return "unknown error"
    tail = lines[-1]
    return tail[:180]


# --------------------------------------------------------------------------- #
# the pipeline
#
# Split in two halves on purpose: the network half runs on a worker thread and
# touches nothing in bpy, the scene half always runs on Blender's main thread.
# Executing bpy operators off the main thread crashes Blender (it did).
# --------------------------------------------------------------------------- #

RETRY_PROMPT = """Running that code gave this error:

%s

The code was:

```python
%s
```

Do one thing: give the fixed code. First one line in English saying what was
wrong, then one ``` block with the whole working code. Nothing else.
"""


def begin_turn(user_text, image_path=None):
    """Main thread: prepare the photo and the turn state."""
    image = None
    if image_path:
        image = prepare_image(image_path)
    return {
        "user_text": user_text,
        "image": image,
        "image_used": image is not None,
        "attempts": 0,
        "prose": "",
        "code": "",
        "created": [],
        "error": "",
    }


def _result(state, ok, reply):
    return {
        "ok": ok,
        "prose": state.get("prose", ""),
        "code": state.get("code", ""),
        "created": state.get("created", []),
        "error": state.get("error", ""),
        "attempts": state.get("attempts", 0),
        "image_used": state.get("image_used", False),
        "reply": reply,
    }


def after_reply(state, reply_text):
    """Main thread: turn one model reply into scene changes.

    Returns ``(done, result, retry_prompt)``. When ``done`` is False the caller
    should send ``retry_prompt`` to the model and call this again with its reply.
    """
    state["attempts"] += 1
    prose, code = extract_code(reply_text)
    if prose:
        state["prose"] = prose

    if not code:
        if state["attempts"] == 1:
            return True, _result(state, True, prose or reply_text.strip()), None
        state["error"] = "the model did not return fixed code"
        return (
            True,
            _result(
                state,
                False,
                (prose or "No code found.")
                + "\nThe model did not return code the second time, so the scene is unchanged.",
            ),
            None,
        )

    ok, error, created = run_code(code)
    if ok:
        state["code"] = code
        state["created"] = created
        if created:
            reply = "%s\n%d object(s) created: %s" % (
                state["prose"] or "Done.",
                len(created),
                ", ".join(created[:6]),
            )
        else:
            reply = (state["prose"] or "Done.") + "\nScene updated."
        return True, _result(state, True, reply), None

    if state["attempts"] < 2:
        return False, None, RETRY_PROMPT % (short_error(error), code)

    state["code"] = code
    state["error"] = short_error(error)
    return (
        True,
        _result(
            state,
            False,
            "This code failed twice, so I stopped. Error: %s\n"
            "Try a smaller request." % state["error"],
        ),
        None,
    )


def process(user_text, image_path=None, call_model=None, history=None):
    """Run one whole chat turn synchronously (used by the headless tests).

    ``call_model(prompt, image)`` returns the model's reply text; ``image`` is
    ``(bytes, mime)`` or None.
    """
    if call_model is None:
        raise ValueError("call_model is required")
    state = begin_turn(user_text, image_path)
    done, result, retry = after_reply(state, call_model(user_text, state["image"]))
    while not done:
        done, result, retry = after_reply(state, call_model(retry, None))
    return result


# --------------------------------------------------------------------------- #
# images
# --------------------------------------------------------------------------- #

def prepare_image(path, max_side=1024):
    """Load a phone photo and hand back JPEG bytes, shrinking it first.

    Blender itself does the decoding, so whatever the port can open works
    (PNG, JPEG, WebP, ...). If Blender cannot open it we send the raw file.
    """
    if not path or not os.path.exists(path):
        return None
    image = None
    try:
        image = bpy.data.images.load(path, check_existing=False)
        width, height = image.size
        longest = max(width, height)
        if longest > max_side:
            factor = max_side / float(longest)
            image.scale(max(1, int(width * factor)), max(1, int(height * factor)))
        tmp = os.path.join(tempfile.gettempdir(), "blender_ai_agent_photo.jpg")
        image.filepath_raw = tmp
        image.file_format = "JPEG"
        image.save()
        with open(tmp, "rb") as handle:
            data = handle.read()
        if data:
            return data, "image/jpeg"
    except Exception:
        pass
    finally:
        if image is not None:
            try:
                bpy.data.images.remove(image)
            except Exception:
                pass

    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except Exception:
        return None
    lowered = path.lower()
    if lowered.endswith(".png"):
        mime = "image/png"
    elif lowered.endswith(".webp"):
        mime = "image/webp"
    elif lowered.endswith((".heic", ".heif")):
        mime = "image/heic"
    else:
        mime = "image/jpeg"
    return (data, mime) if data else None
