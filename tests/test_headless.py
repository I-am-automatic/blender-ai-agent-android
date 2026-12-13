"""Headless proof for the Blender AI Agent add-on.

Run:
  blender --background --factory-startup --python tests/test_headless.py -- dist/blender_ai_agent-1.0.0.zip

It installs the real zip through Blender's own installer, enables it, then
exercises: key test, model list, chat turn, code execution, retry on error,
photo attach, the worker-thread path, and that the API key never reaches a
.blend file. Every network call is faked, so this proves the code paths without
spending the user's API quota.
"""

import base64
import json
import os
import sys
import time
import urllib.error

import bpy

FAILS = []
CHECKS = []


def check(name, condition, extra=""):
    CHECKS.append(name)
    if condition:
        print("PASS  %s" % name)
    else:
        print("FAIL  %s  %s" % (name, extra))
        FAILS.append(name)
    return bool(condition)


def wipe():
    """Empty the scene without touching preferences (read_factory_settings
    would drop the freshly enabled add-on)."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def arg_zip():
    argv = sys.argv
    if "--" in argv:
        rest = argv[argv.index("--") + 1 :]
        if rest:
            return os.path.abspath(rest[0])
    return os.path.abspath("dist/blender_ai_agent-1.0.0.zip")


# --------------------------------------------------------------------------- #
# fake transport
# --------------------------------------------------------------------------- #

class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeTransport:
    """Replaces urllib.request.urlopen and records every request."""

    def __init__(self):
        self.calls = []
        self.reply = None
        self.raise_http = None

    def __call__(self, request, timeout=None, **kwargs):
        body = None
        data = getattr(request, "data", None)
        if data:
            body = json.loads(data.decode("utf-8"))
        self.calls.append({"url": request.full_url, "body": body, "timeout": timeout})
        if self.raise_http is not None:
            raise self.raise_http
        return FakeResponse(self.reply)

    @property
    def last(self):
        return self.calls[-1]


MODELS_PAYLOAD = {
    "models": [
        {
            "name": "models/gemini-2.5-flash",
            "displayName": "Gemini 2.5 Flash",
            "supportedGenerationMethods": ["generateContent", "countTokens"],
            "description": "Fast multimodal model",
        },
        {
            "name": "models/gemini-2.5-pro",
            "displayName": "Gemini 2.5 Pro",
            "supportedGenerationMethods": ["generateContent"],
            "description": "Thinking model",
        },
        {
            "name": "models/text-embedding-004",
            "displayName": "Text Embedding",
            "supportedGenerationMethods": ["embedContent"],
        },
        {
            "name": "models/imagen-3.0-generate",
            "displayName": "Imagen",
            "supportedGenerationMethods": ["generateContent"],
        },
        {
            "name": "models/gemini-2.0-flash-live",
            "displayName": "Live",
            "supportedGenerationMethods": ["generateContent"],
        },
    ]
}


def gemini_reply(text):
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "soch raha hun", "thought": True},
                        {"text": text},
                    ]
                },
                "finishReason": "STOP",
            }
        ]
    }


CUBE_CODE = """Building a cube.
```python
import bpy
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
obj = bpy.context.active_object
obj.name = "AI_Cube"
bpy.ops.object.modifier_add(type='BEVEL')
obj.modifiers["Bevel"].width = 0.05
```
"""

CHAIR_CODE = """Building a chair.
```python
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
seat = bpy.context.active_object
seat.name = "AI_Seat"
seat.scale = (1.2, 1.2, 0.2)
```
"""

BROKEN_CODE = """Trying this.
```python
bpy.ops.mesh.primitive_cube_add()
obj = bpy.context.active_object
obj.name = "AI_Broken"
this_function_does_not_exist()
```
"""


# --------------------------------------------------------------------------- #
# install + enable
# --------------------------------------------------------------------------- #

def install(zip_path):
    print("\n== install ==")
    check("zip exists", os.path.exists(zip_path), zip_path)
    props = [p.identifier for p in bpy.ops.preferences.addon_install.get_rna_type().properties]
    print("addon_install props:", props)
    result = bpy.ops.preferences.addon_install(filepath=zip_path)
    print("addon_install:", result)
    check("install returned FINISHED", "FINISHED" in result)

    import addon_utils

    enabled = addon_utils.enable("blender_ai_agent", default_set=True)
    print("addon_utils.enable:", enabled)
    module = sys.modules.get("blender_ai_agent")
    check("module imported", module is not None)
    return module


# --------------------------------------------------------------------------- #
# tests
# --------------------------------------------------------------------------- #

def test_registration(mod):
    print("\n== registration ==")
    ui = mod.ui
    prefs = bpy.context.preferences.addons["blender_ai_agent"].preferences
    check("preferences object exists", prefs is not None)
    check("panel registered", hasattr(bpy.types, "BLENDER_AI_AGENT_PT_panel"))
    for op in ("send", "test_key", "fetch_models", "pick_image", "clear_chat"):
        check("operator %s registered" % op, hasattr(bpy.ops.blender_ai_agent, op))
    scene = bpy.context.scene
    check("scene.ai_chat exists", hasattr(scene, "ai_chat"))
    check("scene.ai_input exists", hasattr(scene, "ai_input"))
    check("timer registered", bpy.app.timers.is_registered(ui.poll_timer))
    check("no key on fresh install", prefs.api_key == "")
    check("model gate closed", prefs.model in ("", ui.NONE_MODEL), repr(prefs.model))
    return ui, prefs


def test_http_layer(mod):
    print("\n== http layer (fake transport, real request building) ==")
    client = mod.ai_client
    original = client.urllib.request.urlopen
    transport = FakeTransport()
    client.urllib.request.urlopen = transport
    try:
        transport.reply = MODELS_PAYLOAD
        models = client.list_models("gemini", "TEST-KEY-123")
        ids = [m["id"] for m in models]
        check("model list filtered", ids == ["gemini-2.5-flash", "gemini-2.5-pro"], ids)
        check(
            "models url uses v1beta + key",
            "/v1beta/models" in transport.last["url"] and "key=TEST-KEY-123" in transport.last["url"],
            transport.last["url"],
        )

        transport.reply = gemini_reply(CHAIR_CODE)
        text = client.generate(
            "gemini", "TEST-KEY-123", "gemini-2.5-flash",
            system="sys", history=[("user", "pehle"), ("assistant", "theek")],
            user_text="kursi banao", image=(b"\xff\xd8\xff\xe0jpegbytes", "image/jpeg"),
        )
        body = transport.last["body"]
        check("generate url right", ":generateContent" in transport.last["url"], transport.last["url"])
        check("system instruction sent", body.get("systemInstruction", {}).get("parts", [{}])[0].get("text") == "sys")
        check("history sent as contents", len(body.get("contents", [])) == 3, len(body.get("contents", [])))
        parts = body["contents"][-1]["parts"]
        inline = parts[0].get("inlineData", {})
        check("image sent inline", inline.get("mimeType") == "image/jpeg", inline.get("mimeType"))
        check(
            "image base64 round-trips",
            base64.b64decode(inline.get("data", "")) == b"\xff\xd8\xff\xe0jpegbytes",
        )
        check("prompt text in parts", parts[-1].get("text") == "kursi banao")
        check("thought parts skipped", "soch raha hun" not in text, text[:40])
        check("reply parsed", "AI_Seat" in text)

        transport.reply = {"candidates": []}
        try:
            client.generate("gemini", "K", "gemini-2.5-flash", user_text="x")
            check("empty candidates raises", False)
        except client.ApiError as exc:
            check("empty candidates raises", True)
            check("empty reply is plain english", "returned an empty reply" in exc.friendly(), exc.friendly())

        transport.raise_http = urllib.error.HTTPError(
            "u", 400, "bad",
            {},
            __import__("io").BytesIO(
                json.dumps({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}).encode()
            ),
        )
        try:
            client.list_models("gemini", "BAD")
            check("bad key raises", False)
        except client.ApiError as exc:
            check("bad key raises", True)
            check("bad key classified auth", exc.kind == "auth", exc.kind)
            check(
                "bad key message is plain english",
                "API key is wrong" in exc.friendly(),
                exc.friendly(),
            )
        transport.raise_http = None

        transport.reply = {"data": [{"id": "gpt-4o"}, {"id": "text-embedding-3-small"}]}
        openai_models = client.list_models("openai", "sk-x", "https://example.test/v1")
        check(
            "openai list filters embeddings",
            [m["id"] for m in openai_models] == ["gpt-4o"],
            openai_models,
        )
        check("openai url built", transport.last["url"] == "https://example.test/v1/models", transport.last["url"])
    finally:
        client.urllib.request.urlopen = original


def test_pipeline(mod):
    print("\n== pipeline (stub model, real exec in Blender) ==")
    agent = mod.agent
    wipe()

    reply = agent.process("make a cube", call_model=lambda prompt, image: CUBE_CODE)
    check("cube turn ok", reply["ok"], reply)
    check("cube object created", "AI_Cube" in bpy.data.objects, list(bpy.data.objects.keys()))
    check("created list reported", reply["created"] == ["AI_Cube"], reply["created"])
    check("reply mentions object", "1 object(s) created" in reply["reply"], reply["reply"])
    check("code kept for chat", "primitive_cube_add" in reply["code"])

    def two_step(prompt, image):
        if "Running that code gave this error" in prompt:
            return CHAIR_CODE
        return BROKEN_CODE

    wipe()
    retried = agent.process("make a chair", call_model=two_step)
    check("retry used", retried["attempts"] == 2, retried["attempts"])
    check("retry succeeded", retried["ok"], retried)
    check("retry object created", "AI_Seat" in bpy.data.objects)

    wipe()
    failed = agent.process("make a chair", call_model=lambda p, i: BROKEN_CODE)
    check("double failure stops", not failed["ok"])
    check("failure is not a traceback", "Traceback" not in failed["reply"], failed["reply"][:120])
    check("failure is plain english", "failed twice" in failed["reply"], failed["reply"][:80])
    check("failed attempt leaves no junk objects", len(bpy.data.objects) == 0, list(bpy.data.objects.keys()))
    check("short error kept", "NameError" in failed["error"], failed["error"])

    prose_only = agent.process("what can you do", call_model=lambda p, i: "I build 3D scenes, but not this time.")
    check("prose-only turn ok", prose_only["ok"] and prose_only["code"] == "")
    check("prose-only reply kept", "build 3D scenes" in prose_only["reply"])

    blocked = agent.process("import it", call_model=lambda p, i: "```python\nimport os\nos.system('echo hi')\n```")
    check("unsafe import blocked", not blocked["ok"], blocked)
    check("unsafe import message", "is not allowed" in blocked["error"], blocked["error"])

    seen = {}

    def capture(prompt, image):
        seen["image"] = image
        return CUBE_CODE

    agent.process("build it like the photo", image_path=PHOTO, call_model=capture)
    check("photo reached the model", seen.get("image") is not None)
    if seen.get("image"):
        data, mime = seen["image"]
        check("photo converted to jpeg", mime == "image/jpeg" and data[:2] == b"\xff\xd8", (mime, data[:4]))
        check("photo shrunk", len(data) < os.path.getsize(PHOTO), (len(data), os.path.getsize(PHOTO)))

    wrapped = agent.process(
        "make a house",
        call_model=lambda p, i: "```python\ndef main():\n    bpy.ops.mesh.primitive_cube_add()\n```",
    )
    check("main() fallback runs", wrapped["ok"] and "Cube" in bpy.data.objects, wrapped)


def test_threads(mod):
    print("\n== worker thread + queue (as the UI runs it) ==")
    ui = mod.ui
    prefs = bpy.context.preferences.addons["blender_ai_agent"].preferences
    wipe()
    prefs.api_key = "TEST-KEY-123"
    prefs.provider = "gemini"
    # models_json first: the model enum only accepts keys it can see
    prefs.models_json = json.dumps(
        [{"key": "m000", "id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash"}]
    )
    prefs.model = "m000"

    client = mod.ai_client
    original_generate = client.generate
    original_open = client.urllib.request.urlopen
    client.generate = lambda **kwargs: CUBE_CODE
    try:
        scene = bpy.context.scene
        ui.start_chat(bpy.context, "make a cube")
        check("busy while running", ui.is_busy() or not ui.QUEUE.empty())
        deadline = time.time() + 30
        while time.time() < deadline:
            ui.poll_jobs()
            if not ui.is_busy() and ui.QUEUE.empty():
                break
            time.sleep(0.1)
        ui.poll_jobs()
        check("thread turn created object", "AI_Cube" in bpy.data.objects, list(bpy.data.objects.keys()))
        roles = [m.role for m in scene.ai_chat]
        check("chat has user+agent messages", roles[:1] == ["user"] and "agent" in roles, roles)
        check("chat shows the code", "code" in roles, roles)
        check("status updated", scene.ai_status != "", scene.ai_status)

        # second turn: the first reply is broken code, the fix comes back good
        calls = {"n": 0}

        def flaky(**kwargs):
            calls["n"] += 1
            return BROKEN_CODE if calls["n"] == 1 else CHAIR_CODE

        client.generate = flaky
        wipe()
        scene.ai_chat.clear()
        ui.start_chat(bpy.context, "make a chair")
        deadline = time.time() + 30
        while time.time() < deadline:
            ui.poll_jobs()
            if not ui.is_busy() and ui.QUEUE.empty():
                break
            time.sleep(0.1)
        ui.poll_jobs()
        check("threaded retry made two network calls", calls["n"] == 2, calls)
        check("threaded retry created object", "AI_Seat" in bpy.data.objects, list(bpy.data.objects.keys()))
        check("threaded retry told the user", any(m.role == "info" for m in scene.ai_chat), [m.role for m in scene.ai_chat])
        check("threaded retry left no junk", "AI_Broken" not in bpy.data.objects, list(bpy.data.objects.keys()))

        # model fetch through the same queue
        client.urllib.request.urlopen = FakeTransport()
        client.urllib.request.urlopen.reply = MODELS_PAYLOAD
        ui.start_job("models", lambda: client.list_models("gemini", "TEST-KEY-123"))
        deadline = time.time() + 30
        while time.time() < deadline and ui.QUEUE.empty():
            time.sleep(0.05)
        ui.poll_jobs()
        stored = json.loads(prefs.models_json)
        check("models stored in prefs", len(stored) == 2, stored)
        check("entries carry keys", all(e.get("key") for e in stored), stored)
        check("default model picked", ui.active_model(prefs) == "gemini-2.5-flash", ui.active_model(prefs))
        check("default key sorts first", stored[0]["key"] == "m000", stored)
        check("panel names the model", "gemini-2.5-flash" in bpy.context.scene.ai_status, bpy.context.scene.ai_status)
        # a refresh keeps the user's own choice rather than snapping to m000
        ui._handle("models", True, [{"id": "gemini-3-pro-preview", "label": "Pro"}, {"id": "gemini-2.5-pro", "label": "2.5 Pro"}, {"id": "gemini-2.5-flash", "label": "Flash"}])
        check("refresh keeps the user's model", ui.active_model(prefs) == "gemini-2.5-flash", ui.active_model(prefs))
        check("refresh re-keys the list", json.loads(prefs.models_json)[0]["id"] == "gemini-2.5-flash", json.loads(prefs.models_json))
    finally:
        client.generate = original_generate
        client.urllib.request.urlopen = original_open


def test_key_isolation(mod):
    print("\n== api key never lands in the .blend ==")
    prefs = bpy.context.preferences.addons["blender_ai_agent"].preferences
    secret = "AIzaLEAKTESTKEY0123456789"
    prefs.api_key = secret
    path = "/tmp/ai_agent_leak_test.blend"
    bpy.ops.wm.save_as_mainfile(filepath=path)
    with open(path, "rb") as handle:
        blob = handle.read()
    check("blend saved", os.path.getsize(path) > 0)
    check("key not inside the .blend", secret.encode() not in blob)
    scene = bpy.context.scene
    scene.ai_input = "kuch"
    bpy.ops.wm.save_as_mainfile(filepath=path)
    with open(path, "rb") as handle:
        blob = handle.read()
    check("key still absent after scene edit", secret.encode() not in blob)


def test_source_clean(mod):
    print("\n== shipped source has no key ==")
    folder = os.path.dirname(mod.__file__)
    hits = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(folder, name), "r", encoding="utf-8", errors="replace") as handle:
            if "AIza" in handle.read():
                hits.append(name)
    check("no AIza key in add-on source", not hits, hits)


PHOTO = "/tmp/ai_agent_test_photo.png"


def make_photo():
    image = bpy.data.images.new("test_photo", 1600, 1200)
    image.filepath_raw = PHOTO
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)
    print("test photo:", PHOTO, os.path.getsize(PHOTO), "bytes")


def test_model_order(ui):
    print("\n== model order: a general flash model wins, not the alphabet ==")
    # Alphabetically gemini-2.5-flash-lite sorts after gemini-2.5-flash, but a
    # list like this one would otherwise hand the user a lite or preview model.
    ids = [
        "gemini-3-pro-preview",
        "gemini-2.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.0-flash-exp",
        "text-embedding-004",
    ]
    entries = [{"id": i, "label": i} for i in ids]
    ordered = [e["id"] for e in ui.ordered_models(entries)]
    check("general flash first", ordered[0] == "gemini-2.5-flash", ordered)
    check("a gemini name is not a mini model", ui.model_rank("gemini-2.5-flash") == 0, ui.model_rank("gemini-2.5-flash"))
    check("a real mini model is not the default", ui.model_rank("gpt-4o-mini") > 0, ui.model_rank("gpt-4o-mini"))
    check("newest flash beats older flash", ordered.index("gemini-2.5-flash") < ordered.index("gemini-2.0-flash-exp"), ordered)
    check("live model is not the default", ui._default_model(["gemini-2.0-flash-live", "gemini-2.5-flash"]) == "gemini-2.5-flash", ui._default_model(["gemini-2.0-flash-live", "gemini-2.5-flash"]))
    check("lite after general flash", ordered.index("gemini-2.5-flash-lite") > 0, ordered)
    check("exp after general flash", ordered.index("gemini-2.0-flash-exp") > 0, ordered)
    check("default model is that flash", ui._default_model(ids) == "gemini-2.5-flash", ui._default_model(ids))
    # a list with only lite available still picks something usable
    only_lite = ["gemini-2.5-flash-lite", "gemini-2.5-pro"]
    check("lite-only list still picks lite", ui._default_model(only_lite) == "gemini-2.5-flash-lite", ui._default_model(only_lite))
    check("empty list falls back", ui._default_model([]) == ui.NONE_MODEL, ui._default_model([]))
    keyed, key = ui.keyed_models(entries)
    check("keys follow the ranking", [e["key"] for e in keyed] == ["m%03d" % i for i in range(len(keyed))], keyed)
    check("m000 is the general flash", keyed[0]["id"] == "gemini-2.5-flash", keyed[0])
    kept_key = ui.keyed_models(entries, keep_id="gemini-3-pro-preview")[1]
    check(
        "keep_id maps back to its own key",
        kept_key == [e["key"] for e in keyed if e["id"] == "gemini-3-pro-preview"][0],
        kept_key,
    )



def test_certs(mod):
    print("\n== certificate store chain ==")
    import importlib
    import socket
    import ssl
    import urllib.error
    import urllib.request

    certs = getattr(mod, "certs", None) or importlib.import_module(mod.__name__ + ".certs")
    client = mod.ai_client

    certs.reset()
    found = certs.resolve()
    check("a certificate bundle was found", found is not None, found and found[0])
    if found:
        print("   using bundle:", found[0], "->", found[1])
    label = certs.describe()
    check("describe names the source", bool(label), label)

    # a real HTTPS request through Blender's own Python with our context
    ctx, used = certs.context()
    outcome = None
    try:
        with urllib.request.urlopen(
            "https://generativelanguage.googleapis.com/v1beta/models",
            timeout=30,
            context=ctx,
        ) as response:
            outcome = response.status
    except urllib.error.HTTPError as exc:
        outcome = exc.code  # TLS worked; the API just refused the request
    except Exception as exc:
        outcome = repr(exc)
    print("   real https status:", outcome, "via", used)
    check(
        "real HTTPS request completed the TLS handshake",
        isinstance(outcome, int) and 200 <= outcome < 500,
        outcome,
    )

    # the copy that travels inside the add-on, alone, must also verify a real
    # server: that is the path a phone with no system store falls back to
    real_candidates = certs.candidates
    try:
        certs.candidates = lambda: [("bundled cacert.pem", certs.BUNDLED, "file")]
        certs.reset()
        bundled_ctx, bundled_used = certs.context()
        check("the bundled list can be the only source", bundled_used == "bundled cacert.pem", bundled_used)
        bundled_outcome = None
        try:
            with urllib.request.urlopen(
                "https://generativelanguage.googleapis.com/v1beta/models",
                timeout=30,
                context=bundled_ctx,
            ) as response:
                bundled_outcome = response.status
        except urllib.error.HTTPError as exc:
            bundled_outcome = exc.code
        except Exception as exc:
            bundled_outcome = repr(exc)
        print("   bundled-only https status:", bundled_outcome)
        check(
            "real HTTPS works with only the bundled list",
            isinstance(bundled_outcome, int) and 200 <= bundled_outcome < 500,
            bundled_outcome,
        )
    finally:
        certs.candidates = real_candidates
        certs.reset()

    try:
        # nothing anywhere: the one case where an unverified context is used
        certs.candidates = lambda: [("missing", "/nonexistent/cacert.pem", "file")]
        certs.reset()
        check("no bundle falls through", certs.resolve() is None)
        _, unverified = certs.context()
        check("unverified only when nothing exists", unverified == "unverified", unverified)
        check("panel says it is unverified", "not verified" in certs.describe(), certs.describe())
        first = certs.describe()
        check("a missing bundle is not re-scanned every redraw", certs.describe() == first, first)

        # a corrupt bundle in front of a good one is skipped
        broken = "/tmp/ai_agent_broken_cacert.pem"
        with open(broken, "w") as handle:
            handle.write("-----BEGIN CERTIFICATE-----\nnot a certificate\n-----END CERTIFICATE-----\n")
        certs.candidates = lambda: [
            ("broken", broken, "file"),
            ("bundled", certs.BUNDLED, "file"),
        ]
        certs.reset()
        picked = certs.resolve()
        check("a corrupt bundle is skipped", picked is not None and picked[0] == "bundled", picked and picked[0])

        # a bundle that fails mid-flight hands over to the next one
        system = "/etc/ssl/certs/ca-certificates.crt"
        if os.path.exists(system):
            certs.candidates = lambda: [
                ("first", certs.BUNDLED, "file"),
                ("second", system, "file"),
            ]
            certs.reset()
            first = certs.resolve()
            check("first candidate wins", first is not None and first[0] == "first", first and first[0])
            check("invalidate moves on", certs.invalidate() is True)
            second = certs.resolve()
            check("the next candidate takes over", second is not None and second[0] == "second", second and second[0])
    finally:
        certs.candidates = real_candidates
        certs.reset()

    # network failures are named, not lumped together
    cases = [
        (urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed")), "tls"),
        (urllib.error.URLError(socket.gaierror(-2, "Name or service not known")), "dns"),
        (urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")), "offline"),
        (socket.timeout("timed out"), "timeout"),
    ]
    for exc, kind in cases:
        error = client._classify(exc, "bundled cacert.pem")
        check("failure classified as %s" % kind, error.kind == kind, error.kind)
    tls_error = client._classify(cases[0][0], "bundled cacert.pem")
    check(
        "the TLS message names the bundle",
        "certificates: bundled cacert.pem" in str(tls_error),
        str(tls_error),
    )
    check(
        "the TLS message is plain words",
        "trust" in tls_error.friendly().lower(),
        tls_error.friendly(),
    )
    print("   tls message:", tls_error.friendly()[:160])


def test_bundle_shipped(zip_path):
    print("\n== the bundled certificate list ships in the zip ==")
    import zipfile

    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        target = "blender_ai_agent/cacert.pem"
        check("cacert.pem is inside the zip", target in names, names)
        if target in names:
            data = archive.read(target)
            count = data.count(b"BEGIN CERTIFICATE")
            check("cacert.pem holds a real bundle", count > 50, count)
            print("   certificates in bundle:", count)


def main():
    zip_path = arg_zip()
    print("Blender", bpy.app.version_string, "Python", sys.version.split()[0])
    mod = install(zip_path)
    if mod is None:
        print("RESULT: FAIL (install)")
        return
    make_photo()
    ui, prefs = test_registration(mod)
    test_model_order(ui)
    test_certs(mod)
    test_bundle_shipped(zip_path)
    test_http_layer(mod)
    test_pipeline(mod)
    test_threads(mod)
    test_key_isolation(mod)
    test_source_clean(mod)

    print("\n================ SUMMARY ================")
    print("checks:", len(CHECKS), "failed:", len(FAILS))
    if FAILS:
        for name in FAILS:
            print("  FAILED:", name)
        print("RESULT: FAIL")
    else:
        print("RESULT: PASS")


main()
