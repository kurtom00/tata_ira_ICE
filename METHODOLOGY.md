# How to get your own `x-api-key` and `client_secret`

The Tata iRA integration's setup form needs these two values before it can do
anything else — they aren't account credentials, and no API call returns them.
They're constants baked into the official Tata iRA Android app itself (version
`26.8.2`), only obtainable by extracting them from a running copy of that app.

**This is a one-time thing.** `x-api-key`/`client_secret` don't expire or rotate per
login — they're the same two values for as long as you're on this app version. You
enter them once, during the integration's first-time setup in Home Assistant; after
that they're stored in the integration and it never asks for them again, including
if you ever need to re-authenticate (Home Assistant's "Reauthenticate" prompt only
asks for a fresh OTP). The only one of the four values actually tied to a login
session is the `refresh_token`, which the integration renews on its own.

Static analysis of the APK alone can't find these two values (see the note at the
bottom) — getting them requires running a (patched) copy of the real app once.
There are two ways to do that:

## Option A: the guided script (recommended)

[`key_extraction_wizard.py`](key_extraction_wizard.py) automates everything below —
downloading the Android SDK/emulator, decompiling and patching the APK, booting an
emulator, and capturing the keys — as a guided CLI with status tracking, retries,
and a built-in cleanup step. Credit to **Google Antigravity** for building this.

Run it with Python 3 and follow the prompts:

```bash
python3 key_extraction_wizard.py
```

**Platform:** tested and working on **Linux x86_64**. It also runs its steps on
Windows (every tool it uses has a Windows build, and the script branches for it),
but that path hasn't actually been run through end-to-end on a Windows machine —
see Limitations in the main README.

**Time:** budget an hour or more for a first run — mostly waiting on downloads (the
Android SDK + emulator image is 1–3 GB), not the steps themselves.

If you'd rather understand or do it by hand (or the script doesn't work for your
setup), see Option B below — it's the same method, just manual.

## Option B: manual steps

**What you need**

- The Tata iRA app as a split-APK `.xapk` bundle, version `26.8.2` (a different
  version may work but isn't tested — Tata's obfuscated names can shift between
  versions).
- `apktool`, Android SDK `platform-tools` (`adb`) and build-tools (`zipalign`,
  `apksigner`), and an x86_64 Android emulator (AVD) — Android 14 (API 34), Google
  APIs, was used here.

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

**5. Install on the emulator and open the app.**

```bash
adb install-multiple base_patched_aligned.apk config.arm64_v8a.apk config.en.apk config.hdpi.apk
```

Open Tata iRA and tap **Register or Sign In** — you don't need to actually log in or
enter an OTP. The key-exchange (and the export hook) fires as soon as you reach that
screen, before any login happens.

**6. Pull the exported keys.**

```bash
adb shell su 0 cat /data/data/com.tatamotors.oneapp/files/exported_keys.json
```

This JSON has `x_api_key` and `client_secret_value` — the two values the
integration's setup form asks for as `x-api-key` and `client_secret`. Copy them in
there to finish setting up the integration.

## Why this is necessary

Searching the undecompiled APK and its native `libapp.so` directly for these values
(UUIDs, 40-character strings) finds nothing — Tata doesn't ship them in plaintext
anywhere in the app. They're only decrypted in memory at runtime, after the app
completes its own encrypted key-exchange call to Tata's servers. Intercepting that
exchange over the network doesn't work either — Flutter/Dart's networking stack
ignores the system/user TLS trust store, breaking normal MITM proxies. This method
sidesteps both problems: it doesn't touch the network at all, it just asks the
app to write out the keys it already has in memory as soon as it fetches them.
