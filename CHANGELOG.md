# Changelog

All notable changes to this project are documented here. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- The config flow now drives the phone + OTP login itself (`api.py`'s new
  `request_otp`/`verify_otp`/`discover_vins`), ported directly from
  `get_tata_token.py`. First-time setup asks for `x-api-key`, `client_secret`,
  and phone number, sends an SMS OTP, and auto-detects (or lets you pick, if
  there's more than one) your vehicle. Confirmed working end-to-end live.
- Automatic vehicle selection when an account has more than one vehicle
  (`async_step_vehicle`), which the old manual-paste flow had no way to handle.

### Removed
- `get_tata_token.py` — no longer needed; its phone/OTP login now happens inside
  Home Assistant's own setup flow.

### Changed
- Reauthentication (triggered automatically if the stored refresh token stops
  working) now only asks for a fresh OTP — `x-api-key`/`client_secret` are reused
  from the existing config entry instead of being asked for again, since they
  never change for a given app version.
- README and METHODOLOGY.md updated to describe the in-integration OTP flow
  instead of running a separate script.
- README: corrected a stale claim that the card editor supports per-model presets
  and custom image URLs — it doesn't; vehicle images are three fixed filenames
  dropped into `www/images/`.
- Setup form no longer asks for a country code — it's hardcoded to `+91` since
  Tata iRA is India-only, so the phone field now just takes the number itself.
- README: added a note (in "Why there are no command buttons") confirming
  pranavjindal999's EV integration uses the same command-flow and auth-header
  shape already tried here, so PV's 403 rejection is a genuine dead end.

## [1.1.0] - 2026-12-17

### Added
- `key_extraction_wizard.py` — a guided CLI script (Linux/Windows) that automates
  the one-time `x-api-key`/`client_secret` extraction: downloads the Android SDK
  and emulator, patches and signs the APK, boots the emulator, and captures the
  keys, with status tracking, retries, and a cleanup step. Built by Google
  Antigravity.
- `CHANGELOG.md` (this file).

### Changed
- `METHODOLOGY.md` restructured into two options: the guided script above, or the
  original manual steps (now "Option B").
- Clarified in `METHODOLOGY.md` and `README.md` that `x-api-key`/`client_secret`
  are a one-time extraction — they don't change per login, unlike the
  `refresh_token`, which does need renewing (via `get_tata_token.py`) each time.
- Corrected the manual extraction steps: no login/OTP is actually needed, just
  reaching the app's "Register or Sign In" screen triggers the key export.
- `.gitignore` now excludes `captures/` and `tata_ira_workspace/`, so running
  `key_extraction_wizard.py` from inside this repo can never stage your extracted
  secret or the multi-GB SDK/emulator workspace.
- README: added a Limitations note that `key_extraction_wizard.py`'s Windows
  support is implemented but not yet verified end-to-end.
- README Credits: added Google Antigravity for the wizard script; extended
  Ranveer Kumar's credit to cover the emulator-based key-extraction method, which
  was likewise inspired by his project's approach.

## [1.0.0] - 2026-12-16

Initial tagged release.

### Added
- Home Assistant custom component (`custom_components/tata_ira`) for Tata iRA
  petrol/diesel ("PV") vehicles: `device_tracker`, fuel/range/odometer/service-due
  sensors, lock/door/ignition/connectivity/boot/bonnet binary sensors, and a
  Refresh button. Read-only — see README for why remote commands aren't supported.
- Custom Lovelace card (`www/tata-ira-card.js`) with model-aware images and
  fuel/range/service progress bars.
- `get_tata_token.py` — standalone script to obtain a refresh token, VIN,
  `x-api-key`, and `client_secret` via phone + OTP login.
- `README.md` and `METHODOLOGY.md` documenting install, setup, and the
  reverse-engineering method behind the integration.
- MIT license; disclaimer and credits for Ranveer Kumar and Pranav Jindal's prior
  work on Tata's EV API.
