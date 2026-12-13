# About the APK in the releases

`Blender-AI-Agent-1.0.0-arm64.apk` is not a build of Blender from source. It is
a repack of the unofficial Blender 5.3.0 Android port by simfeo, with one
add-on added and the whole thing re-signed.

## Upstream

- Port: https://github.com/simfeo/blender
- Branch: `android`
- Release used: `v5.3.0-android.20261130`, asset `blender-5.3.0-android.apk`
  (the wide-support Mali build, 310,503,390 bytes)
- The port is itself unofficial and is not affiliated with or endorsed by the
  Blender Foundation.

## What the repack changed

Eleven entries were added to the APK. Nothing was removed and nothing that was
already there was modified: all 4,025 original entries are present with an
identical CRC-32, including every native library under `lib/arm64-v8a/` and
every dex file.

Added:

    assets/extract/5.3/extensions/system/blender_ai_agent/    the add-on
    assets/extract/5.3/scripts/startup/zz_ai_agent_autostart.py   enables it once

The release APK ships its Python payload pre-extracted under
`assets/extract/5.3/` rather than as `blender_runtime.zip`, so the add-on goes
in that same tree. Blender's built-in System extension repository picks up
`extensions/system` without any preference change, and anything in
`scripts/startup/` is executed at startup, which is how the add-on turns itself
on without the user opening Preferences.

Three signature files under `META-INF/` were replaced by the new signature.

## Signature

The APK is signed with a key that belongs to this project, not the port's key.
That means it will not install over an existing Blender installation; uninstall
the old one first. `.blend` files on the device are not affected.

## Source offer

Blender and the port are GPL-3.0-or-later. The complete corresponding source of
the Blender side is the upstream repository above, at the tag named.

The add-on's own source is the `blender_ai_agent/` directory in this repository,
which is the complete and preferred form for modification, together with
`build_zip.py` and `tools/build_apk.py` that produce the zip and the APK.

Anyone who receives the APK may ask the person who gave it to them for a copy of
the source, and it is available at the locations above.

The full licence text is in [LICENSE](LICENSE), and a copy also travels inside
the APK at
`assets/extract/5.3/extensions/system/blender_ai_agent/GPL-3.0.txt`.

## Bundled CA certificates

`blender_ai_agent/cacert.pem` is the Mozilla CA certificate bundle, as distributed by the certifi project (MPL-2.0). It ships inside the add-on because the Android port's Python has no usable trust store of its own.
