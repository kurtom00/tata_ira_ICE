"""Async client for the Tata iRA backend.

Reverse-engineered from com.tatamotors.oneapp (iRA 2.0) v26.8.2 — static analysis,
cross-checked against the app UI and verified against live traffic. The recursive
field-finders make the client tolerant of the exact JSON nesting, since Tata's
response shape isn't officially documented.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

from .const import (
    APP_VERSION,
    AUTH_API_KEY,
    CLIENT_ID,
    CLIENT_SECRET,
    PVCX_HOST,
    X_API_KEY,
)


class TataIraError(Exception):
    """Generic API error."""


class TataIraAuthError(TataIraError):
    """Authentication failed / token invalid.

    Must subclass TataIraError (2026-12-16 fix): config_flow.py's `except TataIraError:`
    clauses did not catch this before, since they were two separate Exception subclasses.
    That was harmless while only data-fetch calls raised it (the coordinator's own
    `except TataIraAuthError:` caught it fine there), but once refresh() itself started
    raising it too (a 403 on the refresh call, not just 401), it surfaced as an unhandled
    exception during config flow - shown to the user as a bare "Unknown error occurred"
    instead of the intended "Authentication failed" message.
    """


def _find(obj: Any, *names: str) -> Any:
    """Depth-first search for the first scalar value under any of `names`."""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in names and not isinstance(val, (dict, list)):
                return val
        for val in obj.values():
            hit = _find(val, *names)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for val in obj:
            hit = _find(val, *names)
            if hit is not None:
                return hit
    return None


def _find_vins(obj: Any) -> list[str]:
    """Depth-first search for every 17-character VIN/chassis-number string.

    Ported from get_tata_token.py's find_vins() — same key names, same 17-char
    VIN-length check (chassis numbers are always 17 characters).
    """
    vins: list[str] = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in ("vehicleId", "vin", "chassisNumber") and isinstance(val, str) and len(val) == 17:
                if val not in vins:
                    vins.append(val)
            else:
                vins.extend(v for v in _find_vins(val) if v not in vins)
    elif isinstance(obj, list):
        for item in obj:
            vins.extend(v for v in _find_vins(item) if v not in vins)
    return vins


class TataIraClient:
    """Thin async wrapper over the three iRA hosts."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        device_id: str | None = None,
        access_token: str | None = None,
        refresh_token: str | None = None,
        api_key: str | None = None,
        client_secret: str | None = None,
    ) -> None:
        self._session = session
        self.device_id = device_id or str(uuid.uuid4())
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.api_key = api_key or X_API_KEY
        self.client_secret = client_secret or CLIENT_SECRET
        # Shared between send_command and keep_connected (the background keep-alive
        # loop) so a button press and a background ping never race against each other
        # and step on the same wake-up-device/command-log sequence at once.
        self._command_lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    # headers
    # ------------------------------------------------------------------ #
    def _headers(self, auth: bool = False) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Impersonates Flutter's default HttpClient User-Agent - works in practice,
            # confirmed against live traffic.
            "User-Agent": "Dart/3.5 (dart:io)",
            "Accept-Encoding": "gzip",
            "deviceId": self.device_id,
            "appVersion": APP_VERSION,
            "x-api-key": AUTH_API_KEY,
            "client_id": CLIENT_ID,
        }
        if auth:
            if not self.access_token:
                raise TataIraAuthError("No access token")
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    # ------------------------------------------------------------------ #
    # auth
    # ------------------------------------------------------------------ #
    # The phone/OTP login flow below (check-phonenumber -> verify-phone-otp ->
    # access-token) is ported directly from the standalone get_tata_token.py script
    # (removed 2026-12-20 now that config_flow.py drives this itself) - same three
    # calls, same body/header shapes, confirmed working against the live backend.

    async def request_otp(self, country_code: str, phone: str) -> tuple[str, str]:
        """Start phone login: triggers an SMS OTP, returns (ref_id, user_type)."""
        body = {"countryCode": country_code, "phone": phone, "sendOtp": True}
        headers = {
            **self._headers(),
            "x-api-key": self.api_key,
            "client_secret": self.client_secret,
            "App-Version": APP_VERSION,
        }
        async with self._session.post(
            f"{PVCX_HOST}/mobile/customer/api/v1/check-phonenumber", json=body, headers=headers
        ) as resp:
            data = await self._json(resp, "check-phonenumber")
        res = data.get("results") or {} if isinstance(data, dict) else {}
        ref_id = res.get("refId") or res.get("referenceId")
        if not ref_id:
            raise TataIraError(f"check-phonenumber did not return a reference id: {data}")
        return ref_id, (res.get("userType") or "B2C")

    async def verify_otp(
        self, country_code: str, phone: str, otp: str, ref_id: str, user_type: str
    ) -> None:
        """Verify the OTP and exchange it for an access + refresh token.

        On success, sets self.access_token/self.refresh_token directly, the same
        way refresh() does.
        """
        headers = {
            **self._headers(),
            "x-api-key": self.api_key,
            "client_secret": self.client_secret,
            "App-Version": APP_VERSION,
        }
        body = {"countryCode": country_code, "phone": phone, "otp": otp, "refId": ref_id}
        async with self._session.post(
            f"{PVCX_HOST}/mobile/customer/api/v1/verify-phone-otp", json=body, headers=headers
        ) as resp:
            data = await self._json(resp, "verify-phone-otp")
        res = data.get("results") or {} if isinstance(data, dict) else {}
        verifier = res.get("codeVerifier")
        auth_code = res.get("authCode")
        if not verifier or not auth_code:
            raise TataIraAuthError(f"OTP verify failed: {data}")

        token_headers = {
            **headers,
            "authCode": auth_code,
            "userType": user_type,
            "convertToLoyal": "false",
            "X-Request-ID": str(uuid.uuid4()),
        }
        async with self._session.post(
            f"{PVCX_HOST}/mobile/customer/api/v1/access-token",
            json={"codeVerifier": verifier},
            headers=token_headers,
        ) as resp:
            data = await self._json(resp, "access-token")
        res = data.get("results") or {} if isinstance(data, dict) else {}
        tok = res.get("accessTokenDetails") or res
        at = tok.get("accessToken") or tok.get("access_token")
        rt = tok.get("refreshToken") or tok.get("refresh_token")
        if not rt:
            raise TataIraAuthError(f"access-token did not return a refresh token: {data}")
        self.access_token = at
        self.refresh_token = rt

    async def discover_vins(self) -> list[str]:
        """Return every VIN/chassis number on the logged-in account.

        Requires self.access_token to already be set (e.g. by verify_otp()).
        """
        profile = await self.get_vehicles()
        return _find_vins(profile)

    async def refresh(self) -> str:
        """Exchange the refresh token for a fresh access token."""
        if not self.refresh_token:
            raise TataIraAuthError("No refresh token")
        body = {"refreshToken": self.refresh_token}
        headers = {
            **self._headers(),
            "x-api-key": self.api_key,
            "client_secret": self.client_secret,
            "App-Version": APP_VERSION,
        }
        async with self._session.post(
            f"{PVCX_HOST}/mobile/customer/api/v1/refresh-token", json=body, headers=headers
        ) as resp:
            data = await self._json(resp, "refresh")
        at = _find(data, "accessToken", "access_token")
        if not at:
            raise TataIraAuthError("Refresh did not return an access token")
        self.access_token = at
        new_rt = _find(data, "refreshToken", "refresh_token")
        if new_rt:
            self.refresh_token = new_rt
        return at

    # ------------------------------------------------------------------ #
    # vehicles / data
    # ------------------------------------------------------------------ #
    async def get_vehicles(self) -> Any:
        headers = {
            **self._headers(auth=True),
            "x-api-key": self.api_key,
            "client_secret": self.client_secret,
            "App-Version": APP_VERSION,
        }
        async with self._session.get(
            f"{PVCX_HOST}/mobile/cvp/api/v1/pv/profiles/get-profile", headers=headers
        ) as resp:
            return await self._json(resp, "get-profile")

    async def get_overview(self, virtual_id: str) -> dict[str, Any]:
        """Return the raw vehicle-state telemetry blob for a vehicle."""
        headers = {
            **self._headers(auth=True),
            "x-api-key": self.api_key,
            "vehicleId": virtual_id,
            "App-Version": APP_VERSION,
        }
        async with self._session.get(
            f"{PVCX_HOST}/mobile/cvp/api/v1/pv/vehicle-state", headers=headers
        ) as resp:
            state_data = await self._json(resp, "vehicle-state")
        merged: dict[str, Any] = {}
        try:
            async with self._session.get(
                f"{PVCX_HOST}/mobile/cvp/api/v1/pv/vehicle-health", headers=headers
            ) as hresp:
                health_data = await self._json(hresp, "vehicle-health")
            if isinstance(health_data, dict) and isinstance(health_data.get("results"), dict):
                merged.update(health_data["results"])
        except Exception:
            pass

        if isinstance(state_data, dict) and isinstance(state_data.get("results"), dict):
            merged.update(state_data["results"])
        elif isinstance(state_data, dict):
            merged.update(state_data)
        return merged

    async def send_command(self, virtual_id: str, command: str) -> Any:
        """Log the command, wake the car if it's asleep, send it, then poll for completion.

        This mirrors pranavjindal999/home-assistant-tata-ira-ev's EV integration flow
        (api.py's `_async_send_command_locked`/`_async_wake`), which is confirmed working
        against a real EV on the `/ev/` endpoints, adapted to the `/pv/` endpoints our own
        decompiled app actually uses. Two earlier attempts in this project got this wrong in
        different ways:
          - the first guess sent `process-remote-command` with no prior command-log/wake
            step at all;
          - a later rewrite (by this same assistant) *removed* the command-log step as
            "unverified", which was a mistake — `command_log_body`'s exact
            `{"metadata": "{"+command+":true}"}` shape in the EV reference implementation
            matches what we'd already captured, and the wake step turns out to be essential.

        The `/pv/wake-up-device` and `/pv/check-device-status` endpoints exist in our own
        app too (confirmed as literal strings in b60.smali, inside the method right after
        process-remote-command/get-remote-command-status) but neither earlier pass in this
        project found them, because they're built from a path template
        (".../pv/" + "wake-up-device") rather than appearing as one literal substring.
        Headers for those two calls carry `commandTraceId` from the command-log response,
        matching the EV app's own header-based (not body-based) trace-id convention for
        those two endpoints specifically — this is inferred from the EV reference
        implementation's identical pattern, not independently confirmed from our own app's
        obfuscated header-builder code, which was too deeply inlined to trace statically.

        The process-remote-command body itself has no PIN field (and never will — the
        4-digit app PIN / `encrypted_pass` is checked client-side only, in tp9.smali, and is
        never sent to the backend in any remote-command request/response class).
        """
        async with self._command_lock:
            return await self._send_command_locked(virtual_id, command)

    async def _async_wake_loop(self, trace_headers: dict, command: str) -> bool:
        """GET wake-up-device every 30s (max 4 times), checking check-device-status
        every ~4s, for up to 150s. Returns True once the car reports connected.
        Shared by send_command (an explicit button press) and keep_connected (the
        background keep-alive loop in the coordinator) so there's one wake-loop
        implementation, not two copies that could drift apart.
        """
        deadline = time.monotonic() + 150
        last_wake = 0.0
        wakes = 0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if wakes < 4 and now - last_wake >= 30:
                try:
                    async with self._session.get(
                        f"{PVCX_HOST}/mobile/cvp/api/v1/pv/wake-up-device",
                        headers=trace_headers,
                    ) as wresp:
                        wake_result = await self._json(wresp, "wake-up-device")
                    _LOGGER.info(
                        "send_command(%s): sent wake ping #%d, response=%s",
                        command, wakes + 1, wake_result,
                    )
                except Exception as err:
                    _LOGGER.warning(
                        "send_command(%s): wake ping #%d failed: %s", command, wakes + 1, err
                    )
                wakes += 1
                last_wake = time.monotonic()
            await asyncio.sleep(4)
            try:
                async with self._session.get(
                    f"{PVCX_HOST}/mobile/cvp/api/v1/pv/check-device-status",
                    headers=trace_headers,
                ) as sresp:
                    device_status = await self._json(sresp, "check-device-status")
            except Exception as err:
                _LOGGER.debug("send_command(%s): check-device-status failed: %s", command, err)
                continue
            _LOGGER.debug(
                "send_command(%s): check-device-status raw response=%s", command, device_status
            )
            # Confirmed live (2026-12-16): the shape is
            # {"results": {"parameter": "connectedStatus", "parameterValue": <bool>, ...}}
            # — the awake flag is a value paired with "parameter"=="connectedStatus", not a
            # top-level key, which is why a plain key-name search (deviceState/awake/
            # connected/connectedStatus) never matched it. Keep that generic search as a
            # fallback in case a future response shape goes back to a plain key.
            results = device_status.get("results") if isinstance(device_status, dict) else None
            if (
                isinstance(results, dict)
                and results.get("parameter") == "connectedStatus"
                and results.get("parameterValue") is True
            ):
                state = True
            else:
                state = _find(
                    device_status, "deviceState", "awake", "connected", "connectedStatus"
                )
            _LOGGER.debug("send_command(%s): check-device-status -> awake-ish field=%s", command, state)
            if state is True:
                return True
        return False

    async def keep_connected(self, virtual_id: str) -> bool:
        """Background keep-alive: log a command-link check, and either nudge the
        existing connection or run the full wake loop if it's gone to sleep.

        Mirrors pranavjindal999/home-assistant-tata-ira-ev's
        `_async_keep_connected_locked`: that integration runs this in the background
        on a ~15s timer for as long as Home Assistant is running, so the command link
        is already warm by the time a real command is sent, instead of opening a
        fresh link right before sending one. Live testing on our own petrol-app
        endpoints (2026-12-16) showed the on-demand-only approach gets a command
        accepted (status=PENDING) but the backend later reports it as
        `L4_TIMEOUT` — the car's TCU never actually executes it — which matches a
        link that was only open for a few seconds before the real command arrived.

        Never raises: a failed background ping shouldn't take down the integration or
        interrupt a command in progress (the shared `_command_lock` already keeps the
        two from racing).
        """
        async with self._command_lock:
            try:
                return await self._keep_connected_locked(virtual_id)
            except Exception as err:  # noqa: BLE001 - best-effort background task
                _LOGGER.debug("keep_connected: ping failed: %s", err)
                return False

    async def _keep_connected_locked(self, virtual_id: str) -> bool:
        headers = {
            **self._headers(auth=True),
            "x-api-key": self.api_key,
            "vehicleId": virtual_id,
            "App-Version": APP_VERSION,
        }
        origin = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        # Same command-log call send_command makes, just to read connectedStatus and
        # get a trace id - this does not send a real remote command.
        log_body = {
            "vehicleId": virtual_id,
            "commandName": "LockVehicleCommand",
            "originDateTime": origin,
            "metadata": "{LockVehicleCommand:true}",
        }
        async with self._session.post(
            f"{PVCX_HOST}/mobile/cvp/api/v1/pv/command-log",
            json=log_body,
            headers=headers,
        ) as lresp:
            log_result = await self._json(lresp, "command-log")
        trace_id = _find(log_result, "commandTraceId", "commandId", "traceId")
        connected = _find(log_result, "connectedStatus")
        if not trace_id:
            _LOGGER.debug("keep_connected: no trace id from command-log")
            return False
        trace_headers = {**headers, "commandTraceId": trace_id}
        if connected is True:
            # Already connected - just reset the car's sleep timer with one ping,
            # the same way send_command's wake loop does, instead of waiting out a
            # full wake-confirmation cycle every 15s.
            try:
                async with self._session.get(
                    f"{PVCX_HOST}/mobile/cvp/api/v1/pv/wake-up-device",
                    headers=trace_headers,
                ) as wresp:
                    await self._json(wresp, "wake-up-device")
            except Exception as err:
                _LOGGER.debug("keep_connected: nudge ping failed: %s", err)
            return True
        return await self._async_wake_loop(trace_headers, "keep_connected")

    async def _send_command_locked(self, virtual_id: str, command: str) -> Any:
        headers = {
            **self._headers(auth=True),
            "x-api-key": self.api_key,
            "vehicleId": virtual_id,
            "App-Version": APP_VERSION,
        }
        origin = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

        # 1. Log the command. The response says whether the car's command link is
        #    already connected, and gives a trace id used by the wake/status checks below.
        log_body = {
            "vehicleId": virtual_id,
            "commandName": command,
            "originDateTime": origin,
            "metadata": "{" + command + ":true}",
        }
        _LOGGER.info("send_command(%s): logging command, vehicle=%s", command, virtual_id)
        async with self._session.post(
            f"{PVCX_HOST}/mobile/cvp/api/v1/pv/command-log",
            json=log_body,
            headers=headers,
        ) as lresp:
            log_result = await self._json(lresp, "command-log")
        trace_id = _find(log_result, "commandTraceId", "commandId", "traceId")
        connected = _find(log_result, "connectedStatus")
        _LOGGER.info(
            "send_command(%s): command-log -> trace_id=%s connected=%s",
            command, trace_id, connected,
        )
        if not trace_id:
            _LOGGER.warning("send_command(%s): no trace id from command-log, stopping", command)
            return log_result  # nothing to wake or send against; surface the rejection

        # 2. If the car isn't already connected, wake it: a GET to wake-up-device every
        #    30s (max 4 times), checking check-device-status every ~4s, for up to 150s.
        trace_headers = {**headers, "commandTraceId": trace_id}
        if connected is not True:
            _LOGGER.info("send_command(%s): car not connected, starting wake loop", command)
            awake = await self._async_wake_loop(trace_headers, command)
            if not awake:
                _LOGGER.warning("send_command(%s): car did not wake up within 150s", command)
                return {"error": "The car did not wake up", "command_log": log_result}
            _LOGGER.info("send_command(%s): car is awake, proceeding", command)
        else:
            _LOGGER.info("send_command(%s): car already connected, skipping wake loop", command)

        # 3. Send the actual command. Confirmed live (2026-12-16) via a Frida instrumented
        #    capture of the real app (Java/Kotlin Ktor layer, not static smali analysis):
        #    the real endpoint is pv/vehicle-command (NOT process-remote-command, which was
        #    a wrong guess from static analysis and is almost certainly why every previous
        #    attempt ended in L4_TIMEOUT - we were hitting a stale/unused endpoint). The
        #    real body is just {"commandTraceId": <trace_id>, "config": {}} - commandName/
        #    vehicleId/originDateTime are NOT in this body; the command identity is carried
        #    entirely by commandTraceId, which was already established in command-log above.
        #    No PIN-related field appears anywhere in this flow - confirmed from a live
        #    capture where the command executed successfully with no PIN entered at all,
        #    confirming the app's PIN prompt is a local app-lock gate only, never sent to
        #    the backend.
        # Uses trace_headers (carries the commandTraceId header), not the plain headers
        # dict - fixed 2026-12-16 after a live HA test returned HTTP 404 on this call
        # despite the URL and body matching the live capture exactly. Every other call
        # in this flow (wake loop, status poll) already sends commandTraceId as a header
        # in addition to wherever else it appears; this was the one call that didn't.
        # URL carries the VIN as a trailing path segment, not just as a header - fixed
        # 2026-12-16 after a live 404's own response body revealed the backend's actual
        # routed path: {"path":"/tmlcvp/api/v1/pv/vehicle-command/<VIN>/"} - the header
        # alone wasn't enough; the gateway expects the vehicle id in the URL itself.
        # Headers rebuilt from scratch to match the live capture exactly, instead of
        # inheriting from the generic headers/trace_headers chain - confirmed live
        # (2026-12-16) via a Frida capture of the real app's actual HttpRequestData for
        # this exact call (Ktor's Headers getter needed raw Java reflection to read after
        # several failed attempts; Frida's JS auto-wrap of the return value kept throwing
        # "not a function"). The real request for this one endpoint carries exactly these
        # 9 headers - no Content-Type/User-Agent/Accept-Encoding/deviceId/appVersion, and
        # notably NO commandTraceId header (only in the body) despite every other call in
        # this flow (wake loop, status poll) using it as a header. Sending our generic
        # headers plus an extra commandTraceId header still got a 403 on Authorization
        # parsing even with a freshly-regenerated, known-good token - strongly suggesting
        # this endpoint's gateway does some kind of strict/canonical header validation
        # that an extra or differently-cased header set throws off.
        vehicle_command_headers = {
            "X-Request-ID": str(uuid.uuid4()),
            "Accept": "application/json",
            "vehicleId": virtual_id,
            "command-name": command,
            "x-api-key": self.api_key,
            "client_id": CLIENT_ID,
            "Cache-Control": "no-cache, no-store",
            "Authorization": f"Bearer {self.access_token}",
            "App-Version": APP_VERSION,
            "Accept-Charset": "UTF-8",
        }
        process_body = {"commandTraceId": trace_id, "config": {}}
        async with self._session.post(
            f"{PVCX_HOST}/mobile/cvp/api/v1/pv/vehicle-command/{virtual_id}/",
            json=process_body,
            headers=vehicle_command_headers,
        ) as presp:
            process_result = await self._json(presp, "vehicle-command")

        _LOGGER.info("send_command(%s): vehicle-command -> %s", command, process_result)

        # 4. Poll for completion. Confirmed live: this is a GET (no body) with the same
        #    commandTraceId header used for the wake loop above - NOT a POST with a
        #    commandId/vehicleId JSON body. The real app polls much faster than our old
        #    5s cadence (roughly every 0.5-1.6s in a live capture), so match that instead
        #    of waiting 5s between every attempt.
        last_status: Any = None
        status_result: Any = None
        deadline = time.monotonic() + 300  # up to 5 minutes total
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            await asyncio.sleep(1)
            try:
                async with self._session.get(
                    f"{PVCX_HOST}/mobile/cvp/api/v1/pv/vehicle-command-status",
                    headers=trace_headers,
                ) as cresp:
                    status_result = await self._json(cresp, "vehicle-command-status")
            except Exception as err:
                _LOGGER.debug(
                    "send_command(%s): status poll #%d failed: %s", command, attempt, err
                )
                continue
            last_status = _find(status_result, "status")
            _LOGGER.info(
                "send_command(%s): status poll #%d -> status=%s", command, attempt, last_status
            )
            if last_status and last_status.lower() not in (
                "inprogress",
                "in_progress",
                "pending",
                "yettoconfirm",
                "queued",
            ):
                _LOGGER.info("send_command(%s): finished with status=%s", command, last_status)
                return status_result
        _LOGGER.warning(
            "send_command(%s): timed out waiting for completion (last status=%s)",
            command, last_status,
        )
        return {"process_result": process_result, "last_status": last_status, "timed_out": True}

    # ------------------------------------------------------------------ #
    # low-level with 401 auto-refresh
    # ------------------------------------------------------------------ #
    async def _get(self, url: str) -> Any:
        for attempt in (1, 2):
            async with self._session.get(url, headers=self._headers(auth=True)) as resp:
                if resp.status in (401, 403) and attempt == 1:
                    await self.refresh()
                    continue
                return await self._json(resp, url)

    async def _post(self, url: str, body: dict) -> Any:
        for attempt in (1, 2):
            async with self._session.post(
                url, json=body, headers=self._headers(auth=True)
            ) as resp:
                if resp.status in (401, 403) and attempt == 1:
                    await self.refresh()
                    continue
                return await self._json(resp, url)

    @staticmethod
    async def _json(resp: aiohttp.ClientResponse, ctx: str) -> Any:
        text = await resp.text()
        # Tata's backend returns 403 (not just 401) for an invalid/expired/revoked
        # session - confirmed live (2026-12-16): logging into the emulator invalidated
        # the Android session Home Assistant was using, and the resulting failure showed
        # up as HTTP 403 on vehicle-state, not 401. Treating only 401 as an auth failure
        # meant this case fell through to a generic UpdateFailed instead of triggering
        # Home Assistant's reauth flow, leaving no "Reconfigure"/"Reauthenticate" option
        # in the UI - just a stuck "Failed setup, will retry".
        if resp.status in (401, 403):
            # Include the response body (truncated) - the bare status code alone gave no
            # way to tell "token expired" apart from "key/secret mismatch" apart from
            # "account/session revoked" without separately turning on debug logging and
            # reading the raw HTTP log every time.
            raise TataIraAuthError(f"{ctx}: HTTP {resp.status}: {text[:300]}")
        if resp.status >= 400:
            # Include the response body here too (not just for 401/403) - a bare "HTTP 404"
            # gave no way to tell a wrong path apart from a WAF/gateway rejection with its
            # own reason in the body, without separately turning on debug logging.
            raise TataIraError(f"{ctx}: HTTP {resp.status}: {text[:300]}")
        try:
            return await resp.json(content_type=None)
        except Exception as err:  # noqa: BLE001
            raise TataIraError(f"{ctx}: response was not valid JSON") from err


def parse_overview(data: dict[str, Any]) -> dict[str, Any]:
    """Flatten the overview blob into the fields HA entities use.

    Field names confirmed against the app UI (odometer, fuel %, fuel range, lock
    status, location, connectivity). Exact JSON keys are resolved defensively.
    """
    odo_m = _as_float(_find(data, "odometerInMeters"))
    odo_km = round(odo_m / 1000.0, 1) if odo_m is not None else _as_float(_find(data, "odometer", "odo", "mileage"))
    lat = _as_float(_find(data, "gpsLatitude", "latitude", "lat"))
    lon = _as_float(_find(data, "gpsLongitude", "longitude", "lon", "lng"))
    addr = _find(data, "address")
    if not addr and lat is not None and lon is not None:
        addr = f"{lat:.5f}, {lon:.5f}"
    return {
        "latitude": lat,
        "longitude": lon,
        "address": addr,
        "odometer": odo_km,
        "fuel_percent": _as_float(_find(data, "fuelLevelPercentage", "fuelRemaining", "fuelLevel", "fuel")),
        "fuel_range_km": _as_float(data.get("distancetoEmptyNonEV") if data.get("distancetoEmptyNonEV") is not None else _find(data, "distanceToEmpty", "range", "fuelRange")),
        "lock_status": _find(data, "vehicleLockState", "lockStatus", "vehicleStatus", "doorLockStatus"),
        "next_service_days": _as_float(_find(data, "nextServiceDueDays")),
        "next_service_km": _as_float(_find(data, "nextServiceDueKm")),
        "battery_level": _as_float(_find(data, "vehicleBatteryLevel")),
        "tpms_fl": _as_float(_find(data, "frontLeftWheelTyrePressure")),
        "tpms_fr": _as_float(_find(data, "frontRightWheelTyrePressure")),
        "tpms_rl": _as_float(_find(data, "rearLeftWheelTyrePressure")),
        "tpms_rr": _as_float(_find(data, "rearRightWheelTyrePressure")),
        "door_fl": _find(data, "leftFrontDoorOpenFlag"),
        "door_fr": _find(data, "rightFrontDoorOpenFlag"),
        "door_rl": _find(data, "leftRearDoorOpenFlag"),
        "door_rr": _find(data, "rightRearDoorOpenFlag"),
        "boot_open": _find(data, "tailGateOpenFlag"),
        "bonnet_open": _find(data, "bonnetOpenFlag"),
        "connected": bool(_as_float(_find(data, "gsmSignalStrength"))),
        "ignition": _find(data, "ignitionOn"),
        "last_synced": _find(data, "eventDateTime", "lastSynced", "lastUpdated", "timestamp", "lastUpdatedTime"),
    }


def _as_float(val: Any) -> float | None:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
