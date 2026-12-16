# How to get your own `x-api-key` and `client_secret`

`get_tata_token.py` needs these two values before it can do anything else — they
aren't account credentials, and no API call returns them. They're constants baked
into the official Tata iRA Android app itself (version `26.8.2`), only obtainable by
extracting them from a running copy of that app, once. Static analysis of the APK
alone can't find them (see the note at the bottom) — this walks through the method
that worked, step by step.

**Platform:** done and verified on **Linux x86_64**. All the tools below also run on
Windows/macOS, so it should work there too, but that hasn't been tested.

**Time:** budget an hour or more for a first attempt — mostly waiting on downloads
(the Android SDK + emulator image is 1–3 GB), not the steps themselves. If you
already have the SDK, an AVD, and `apktool`/`zipalign`/`apksigner` installed, the
actual capture (steps 4–6) is closer to 10–15 minutes.

## What you need

- The Tata iRA app as a split-APK `.xapk` bundle, version `26.8.2` (a different
  version may work but isn't tested — Tata's obfuscated names can shift between
  versions).
- `apktool`, Android SDK `platform-tools` (`adb`) and build-tools (`zipalign`,
  `apksigner`), and an x86_64 Android emulator (AVD) — Android 14 (API 34), Google
  APIs, was used here.
- Your own Tata iRA account, to log in once during capture.

## Steps

**1. Unpack and decompile the APK.**

```bash
apktool d -r -f com.tatamotors.oneapp.apk -o oneapp_decoded
```

**2. Find the key-handling classes in the decompiled smali.**

Search for the getter method names `getX_api_key` and `getClient_secret_value` —
don't rely on the exact class names below, they're likely to differ by app version:

- The class holding the decrypted runtime keys (`AllKeyResults`) — `26.8.2` has this
  at `com.tatamotors.oneapp.mw`.
- The class wrapping `EncryptedSharedPreferences` — `26.8.2` has this at
  `com.tatamotors.oneapp.i13` (optional, see step 3).

**3. Add a smali hook that exports the keys to a file.**

Create `smali_classes3/com/tatamotors/oneapp/KeyExport.smali` with a static method
that takes the `AllKeyResults` object, reads `getX_api_key()` /
`getClient_secret_value()` off it, and writes them as JSON to
`/data/data/com.tatamotors.oneapp/files/exported_keys.json`.

Call it right after the app assigns that object to its field — find this line in
`mw.smali`:

```smali
iput-object v1, v0, Lcom/tatamotors/oneapp/mw;->b:Lcom/tatamotors/oneapp/model/login/AllKeyResults;
```

and insert an `invoke-static` to your export method directly after it, passing the
same object (`v1`).

**4. Rebuild, align, and sign the APK.**

```bash
apktool b oneapp_decoded -o base_patched.apk
zipalign -f -p 4 base_patched.apk base_patched_aligned.apk
apksigner sign --ks debug.keystore base_patched_aligned.apk
```

Also `zipalign` the other, unmodified split APKs (`config.arm64_v8a.apk`,
`config.en.apk`, `config.hdpi.apk`) the same way.

**5. Install on the emulator and log in.**

```bash
adb install-multiple base_patched_aligned.apk config.arm64_v8a.apk config.en.apk config.hdpi.apk
```

Launch the app, log in with your own phone number + OTP as normal, and wait until
the vehicle dashboard loads. The export hook fires as soon as you're logged in.

**6. Pull the exported keys.**

```bash
adb shell su 0 cat /data/data/com.tatamotors.oneapp/files/exported_keys.json
```

This JSON has `x_api_key` and `client_secret_value` — the two values
`get_tata_token.py` asks for. Save it as `captures/exported_keys.json` next to the
script (same key names) and it'll be picked up automatically; otherwise just copy
the two values out by hand when the script prompts for them.

## Why this is necessary

Searching the undecompiled APK and its native `libapp.so` directly for these values
(UUIDs, 40-character strings) finds nothing — Tata doesn't ship them in plaintext
anywhere in the app. They're only decrypted in memory at runtime, after the app
completes its own encrypted key-exchange call to Tata's servers. Intercepting that
exchange over the network doesn't work either — Flutter/Dart's networking stack
ignores the system/user TLS trust store, breaking normal MITM proxies. This method
sidesteps both problems: it doesn't touch the network at all, it just asks the
already-logged-in app to write out the keys it already has in memory.
