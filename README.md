# Tata iRA — Home Assistant custom component

<img src="custom_components/tata_ira/icon.png" width="96" height="96" alt="Tata iRA icon">

> **Disclaimer:** This is an independent, community-built integration, not
> affiliated with, endorsed by, or supported by Tata Motors in any way. It was
> built by reverse-engineering the public Tata iRA mobile app (version `26.8.2`)
> and its network traffic. Use at your own risk.

Brings your Tata iRA connected car (petrol/diesel product line, internally coded "PV" by
Tata — likely short for "Passenger Vehicle", as distinct from their separate EV line) into
Home Assistant as one device, read-only:

- **`device_tracker`** — GPS position (lat/lon + reverse-geocoded address)
- **Sensors** — Fuel %, Range (km), Odometer (km), Location address, Next service
  due (days/km), 12V battery (V), Tire pressure FL/FR/RL/RR
- **Binary sensors** — Lock (on = unlocked), Connected, Ignition, Doors
  (FL/FR/RL/RR), Boot, Bonnet
- **Button** — Refresh (reloads the integration / forces an immediate poll)

Built and verified against a 2022 Tata Punch 1.2 Revotron (petrol AMT). Tire
pressure and Bonnet sensors are implemented but untested on this vehicle (that
Punch trim has neither) — they should work on trims/models that report them, but
please confirm and report back.

## Install

### Via HACS / Marketplace
Home Assistant **2026.11+** has HACS built in as **Settings → Marketplace** (no separate
HACS integration to install). On **2026.10 or older**, install HACS itself first, then use
its own Integrations tab instead of Marketplace below — the steps are otherwise identical.

1. Settings → Marketplace (or HACS → Integrations on older versions) → ⋮ → Custom
   repositories → add this repo's URL as an "Integration".
2. Search for "Tata iRA" and install it.
3. Restart Home Assistant.

### Manual
1. Copy the `custom_components/tata_ira` folder into your HA
   `config/custom_components/`. Final path:
   `config/custom_components/tata_ira/manifest.json`.
2. Restart Home Assistant.
3. Settings → Devices & Services → **Add Integration** → "Tata iRA".
4. Run `get_tata_token.py` on any computer with Python 3 (no Home Assistant access
   needed) — it will ask for your iRA account's phone number and the SMS OTP, then
   print a **Refresh Token**, **Chassis Number (VIN)**, **x-api-key**, and
   **client_secret**.

   **The script needs the `x-api-key` and `client_secret` already in hand before it
   can do anything else** — they aren't something OTP login produces, and there's no
   API call that returns them. They're constants baked into the official Tata iRA
   Android app itself (version `26.8.2`), only obtainable by extracting them from a
   running copy of that app. **This is a one-time thing** — these two values don't
   change per login, so once you have them you never need to extract them again;
   every future run of `get_tata_token.py` only needs your phone + OTP to get a
   fresh **Refresh Token** (the one value that's actually tied to a login session).
   See **[METHODOLOGY.md](METHODOLOGY.md)** for both a guided script that automates
   the extraction and the manual steps it's based on. Without `x-api-key`/
   `client_secret`, the script stops at its very first prompt.

   Once you have those two values, running the script itself is quick: it first
   asks for your **x-api-key** and **client_secret** (paste what you obtained
   above), then your **country code** and **phone number**. It sends you an SMS
   OTP and prompts you to enter it (you get 3 tries before a 5-minute lockout). On
   a correct OTP it immediately prints all four values — Refresh Token, Chassis
   Number (VIN), x-api-key, and client_secret — ready to copy into Home Assistant.
5. Paste those four values into the integration's setup form. The integration
   stores the refresh token and renews its own access token automatically — you
   only do the OTP login once (or again later, if you ever need to re-authenticate).

Polls every 5 minutes.

## Why there are no command buttons

This integration cannot currently send Lock/Unlock/Horn/Lights/Engine start-stop
commands to a petrol/diesel ("PV") vehicle. Every attempt to call Tata's
`pv/vehicle-command` endpoint — with headers, body, and tokens matched exactly
against a live capture of the official app, including the app's own just-used
working token replayed immediately afterward — is rejected with HTTP 403
("Invalid key=value pair ... in Authorization header"), a message that turns out
to be misleading boilerplate rather than the real cause. Freshness of the token,
the trace ID, header casing/order, and even TLS/JA3 fingerprint were all ruled
out as the cause through direct testing.

The official app also prompts for your 4-digit app PIN before a command succeeds,
which strongly suggests the backend expects something derived from that PIN (or
some other signed, session-bound value) that cannot be reconstructed from outside
the app. This integration therefore ships read-only. The underlying
`send_command()` plumbing is still in `api.py`, correctly wired to the right
endpoint/headers/body shape, but unreachable from the UI — kept there as a
starting point if someone finds the missing piece.

Two public reference projects exist for Tata's **EV** product line
(`evcx.api.tatamotors`, a different host and path than the `pvcx.api.tatamotors`
this integration uses) and do have working command buttons — but that doesn't
carry over here, since the EV and PV (petrol/diesel) command endpoints are
different systems with different auth requirements.

If you get command execution working, a PR is very welcome.

## Custom Lovelace card

A custom card (`www/tata-ira-card.js`) is included and auto-registered — add it to
a dashboard as a Manual card with `type: custom:tata-ira-card`. It shows the model
name, Home/Away + odometer, an Online/Offline dot, a car image, fuel/range and
service-due progress bars, and the Refresh button.

The card editor supports all Tata iRA model variants (incl. Kaziranga, Camo, Dark
editions) and lets you set custom image URLs per vehicle state.

<img src="custom_components/tata_ira/docs/dashboard-card.jpg" width="280" alt="Dashboard card screenshot">

### Custom card images (`www/images/`)

Drop your own vehicle photos into `custom_components/tata_ira/www/images/` using
these exact filenames (`.gif`, `.jpg`, `.jpeg`, or `.png` all work; for `driving`,
`.gif` is checked first so you can use an animated image):

- `parked.jpg` — shown when at Home with Ignition Off
- `lights_on.jpg` — shown when at Home with Ignition On
- `driving.gif` — shown when Away / Driving

After adding or replacing images, force-refresh your browser (`Ctrl+Shift+R`) to
clear the cache.

## Be gentle

Polling the car's TCU draws on the 12V battery. The default 5-minute polling is
safe; don't shorten it further — it isn't worth the battery drain or the risk of
the account getting rate-limited.

## Limitations

- **India only (`+91`)** — Tata iRA is only offered in India.
- **No remote commands** — see above.
- **Petrol/diesel only** — this integration targets the PV product line
  specifically; it is not for Tata's EV models (different host, different auth).
- **Single-session limit is per-platform, not global** — Tata SSO allows one active Android
  session and one active iOS session at the same time, but not two Android sessions. Since
  this integration authenticates as an Android client, generating/refreshing its token is
  **not tested against, and may conflict with**, the official iRA app logged in on your own
  Android phone — logging into one may invalidate the other's session. If you use the iRA app
  on **iOS** instead, this doesn't apply.
- **`key_extraction_wizard.py`'s Windows support is unverified** — every tool it
  uses has a Windows build and the script branches correctly for it, but it has
  only actually been run end-to-end on Linux. It should work on Windows; that just
  hasn't been confirmed.

## Credits

- Google Antigravity — built [`key_extraction_wizard.py`](key_extraction_wizard.py),
  the guided script that automates the one-time `x-api-key`/`client_secret`
  extraction in [METHODOLOGY.md](METHODOLOGY.md).
- [Ranveer Kumar's `tata-ev-home-assistant`](https://github.com/ranveerkumar/tata-ev-home-assistant)
  — `get_tata_token.py`'s phone/OTP login flow was inspired by this project's
  approach to Tata's auth endpoints, and the emulator-based key-extraction method
  in `key_extraction_wizard.py`/METHODOLOGY.md was likewise inspired by this
  project's own manual extraction approach.
- Special thanks to [Pranav Jindal](https://github.com/pranavjindal999) — his
  [`home-assistant-tata-ira-ev`](https://github.com/pranavjindal999/home-assistant-tata-ira-ev)
  was a valuable reference for understanding Tata's wider iRA API shape (even
  though it targets the EV product line, a different host/path than this
  integration's petrol/diesel one).
