# Blender AI Agent

An AI agent inside Blender's sidebar. Type what you want, attach a photo if you
like, and the model writes `bpy` code that builds it in the scene.

It ships two ways from this repo:

1. **One APK with everything inside** - the unofficial Blender Android port with
   this add-on baked in and enabled, so there is nothing to install separately.
2. **The add-on zip** - for an existing Blender on a desktop or a phone that
   already has the port.

## Option 1: the APK (phone)

Download `Blender-AI-Agent-1.0.0-arm64.apk` from the Releases page.

- It is a repack of simfeo's unofficial Blender 5.3.0 Android port with the
  add-on added. See [NOTICE-APK.md](NOTICE-APK.md) for exactly what changed and
  where the source is.
- It is signed with its own key, so if you already have Blender installed you
  must **uninstall it first**. Your `.blend` files on the phone are not touched
  and still open.
- arm64 only, Android 12 or newer, Vulkan. That is the port's requirement, not
  this add-on's.

After installing, open Blender, press `N` for the sidebar, and open the
**AI Agent** tab. The add-on is already enabled.

## Option 2: the add-on zip

`dist/blender_ai_agent-1.0.1.zip` in a build, or build it yourself:

```bash
python3 build_zip.py 1.0.1
```

Install either way, the same zip works in both menus:

- `Edit > Preferences > Add-ons > dropdown > Install from Disk...` then tick
  **AI Agent**.
- `Get Extensions > dropdown > Install from Disk...`

## First run

The panel shows a setup flow until a key and a model are set:

1. Paste a Google AI Studio key. The **Where to get a key** button copies
   `https://aistudio.google.com/apikey`.
2. **Test key** checks it against the live API, then fetches the real model list
   from the provider.
3. Pick a model from that list. Chat models only; embeddings, image generators
   and live audio models are filtered out.

The key is stored in the add-on's preferences only. It is never written to the
scene, to the `.blend`, or to any file the add-on ships.

## Using it

- Type a request and press **Send**. The reply, the generated code, and the
  result all appear in the chat.
- **Attach photo** opens the file browser. The image is downscaled to 1024px and
  sent inline, so the model can build from the picture.
- **Popup** opens the panel as a floating window, which is easier on a phone
  than a narrow sidebar.
- **Change key / model** at the bottom reopens the setup.

## How a turn runs

1. Worker thread: one HTTPS call to the provider, `urllib` only.
2. Main thread: the reply is split into prose and one ```python block, and the
   code is executed with a restricted `exec`.
3. If it raises, the objects it created are removed again, the traceback goes
   back to the model once, and its fixed code is run. After a second failure the
   agent stops and says so in the chat.

`bpy` work never happens off the main thread. Doing that crashes Blender, which
is why the two halves are split this way.

### Sandbox

Generated code runs with a builtins allowlist and an `__import__` that only
permits `bpy`, `math`, `mathutils`, `random` and `bmesh`. No filesystem, no
network, no `os`/`sys`/`subprocess`.

## Providers

- **Gemini** (default): `generativelanguage.googleapis.com/v1beta`, using
  `models.list` and `models/{model}:generateContent`, images as `inlineData`.
- **OpenAI-compatible**: set a base URL, and it uses `/models` and
  `/chat/completions` with `image_url` data URLs.

## Tests

```bash
python3 build_zip.py 1.0.1
blender --background --factory-startup --python tests/test_headless.py -- dist/blender_ai_agent-1.0.1.zip
blender --background --factory-startup --python tests/test_extension_install.py -- dist/blender_ai_agent-1.0.1.zip
```

`test_headless.py` installs the real zip through Blender's own installer and
runs 68 checks: registration, both providers' wire format (fake transport, real
request building), model filtering, code execution, the retry path, the rollback
on failure, photo downscaling, the worker-thread path, and that the API key
never reaches a saved `.blend`.

`tests/ui_shots.py` takes screenshots of the panel under Xvfb.

## Limits

- No streaming: one request, one reply.
- Chat context is trimmed to the last 8 messages.
- A failed generation is rolled back for the objects it created, not for
  anything else it changed.
- Verified headless on Blender 5.3.1 with Python 3.13. The Android port itself
  was confirmed on the same version, but the phone is the real test.
- On an entry-level phone (Mali-G57 class GPU) this is usable for small scenes
  and slow for anything heavy. The add-on adds no rendering cost; the port's
  viewport is what costs.

## Licence

GPL-3.0-or-later. The APK also contains Blender, which is GPL-3.0-or-later, so
the repack carries the same licence and a source offer. See
[NOTICE-APK.md](NOTICE-APK.md).
