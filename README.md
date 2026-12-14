# AI Agent for Blender

An AI agent inside Blender's sidebar. Type a request, attach a photo, and the
model writes `bpy` code that builds it in the scene.

Built for the unofficial Blender Android port (simfeo's wide-support 5.3.x line,
arm64, Mali/Vulkan 1.1), so it is **pure Python, standard library only** - no
compiled dependencies, no `requests`.

## Which Blender

One zip, every current Blender:

| Blender | Status |
| --- | --- |
| 4.5 LTS (4.5.9 tested) | works, both install routes |
| 5.0 - 5.3 (5.3.1 tested) | works, both install routes |

`blender_version_min` is `4.2.0`, the first release with the extension system,
so 4.2 and later all accept the zip. On **Intel Macs use Blender 4.5 LTS**:
there is no macOS Intel build of Blender 5.x. Step-by-step for that setup is in
[INSTALL-MACOS-INTEL.md](INSTALL-MACOS-INTEL.md).

## Install

Either path works with the same zip:

1. `Edit > Preferences > Add-ons > arrow menu > Install from Disk...` then tick
   **AI Agent** (the route Blender 4.5 users take).
2. `Get Extensions > arrow menu > Install from Disk...` (Blender extension
   install; the zip carries a `blender_manifest.toml`).
3. Unpacked into a `scripts/addons` folder and enabled by hand (the oldest
   route; `bl_info` is there for it).

All three are covered by tests - see [Tests](#tests).

## First run

The panel shows a setup flow until a key and a model are set:

1. Paste a Google AI Studio key (`https://aistudio.google.com/apikey`).
2. **Test key** - the key is checked against the live API, then the real model
   list is fetched from the provider and a general Flash model is picked for you.
3. Change it from the model list if you want another (only chat/vision-capable
   models are kept). The panel shows which certificate store it found, which is
   what to quote if a request ever fails.

The key lives in the add-on's preferences only. It is never written to the
scene, the `.blend`, or any file the add-on ships.

## Using it

* Type a request, press **Send**. The reply, the generated code, and the result
  all appear in the chat.
* **Attach photo** opens the file browser; the image is downscaled to 1024px and
  sent inline so the model can build from the photo.
* **Popup** opens the panel as a floating window - easier on a phone screen than
  a narrow sidebar.

## How a turn runs

1. Worker thread: one HTTPS call to the provider (`urllib`, no third-party code).
2. Main thread: the reply is split into prose + one ```python block, and the
   code is executed with a restricted `exec`.
3. If it raises, the objects it created are removed again, the traceback goes
   back to the model once, and its fixed code is executed. After a second
   failure the agent stops and explains in plain English.

`bpy` work never happens off the main thread - doing that crashes Blender.

### Sandbox

`exec` runs with a builtins allowlist and an `__import__` that only permits
`bpy`, `math`, `mathutils`, `random`, `bmesh`. No filesystem, no network, no
`os`/`sys`/`subprocess` from generated code.

## Providers

* **Gemini** (`generativelanguage.googleapis.com/v1beta`): `models.list`,
  `models/{model}:generateContent`, images as `inlineData`.
* **OpenAI-compatible**: set a base URL; uses `/models` and
  `/chat/completions` with `image_url` data URLs.

## Layout

```
blender_ai_agent/
  __init__.py            registration, scene properties, timer
  ai_client.py           urllib transport, Gemini + OpenAI-compatible, errors
  agent.py               prompt, code extraction, sandboxed exec, retry, images
  ui.py                  panel, operators, worker-thread queue
  blender_manifest.toml  extension manifest (same zip installs both ways)
```

## Tests

```bash
python3 build_zip.py 1.0.3
BLENDER=/path/to/blender

$BLENDER --background --factory-startup --python tests/test_headless.py -- dist/blender_ai_agent-1.0.3.zip
$BLENDER --background --factory-startup --python tests/test_extension_install.py -- dist/blender_ai_agent-1.0.3.zip
BLENDER_USER_SCRIPTS=/tmp/legacy_scripts $BLENDER --background --factory-startup \
    --python tests/test_legacy_install.py -- dist/blender_ai_agent-1.0.3.zip
```

All three run against **Blender 4.5.9 LTS and 5.3.1**, and all pass on both:

* `test_headless.py` - 107 checks. Installs the real zip through Blender's
  installer and covers registration, the wire format of both providers (fake
  transport, real request building), model filtering and ordering, the
  certificate bundle chain, code execution, the retry path, rollback on
  failure, photo downscaling, the worker-thread path, and that the API key
  never reaches a saved `.blend`.
* `test_legacy_install.py` - 10 checks. Unpacks the zip into a `scripts/addons`
  folder, enables it the pre-extension way, and runs a real codegen turn that
  builds geometry.
* `test_extension_install.py` - installs through the extension system and checks
  the panel, scene properties and preferences register.

`tests/ui_shots.py` takes real screenshots of the panel under Xvfb.

## Limits

* No streaming: one request, one reply.
* Long chats are trimmed to the last 8 messages of context.
* A failed generation cannot be rolled back beyond the objects it created.
* Verified headless on Blender 5.3.1 / Python 3.13; the Android port itself can
  only be confirmed on the device.

## Licence

GPL-3.0-or-later.
