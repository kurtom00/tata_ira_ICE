#!/usr/bin/env python3
"""Tata iRA (PV) Refresh Token & VIN Extractor (no emulator needed).

The phone/OTP login flow this script drives was reverse-engineered with
Google Antigravity.
"""
import json
import os
import urllib.error
import urllib.request
import uuid

BASE = "https://pvcx.api.tatamotors"
CLIENT_ID = "TML-ANDROID-APP"
APP_VERSION = "26.8.2"

BANNER = r"""
====================================================================
   _____      _          _ ____      _
  |_   _|_ _| |_ __ _   (_)  _ \    / \
    | |/ _` | __/ _` |  | | |_) |  / _ \
    | | (_| | || (_| |  | |  _ <  / ___ \
    |_|\__,_|\__\__,_|  |_|_| \_\/_/   \_\

           Tata iRA Refresh Token & VIN Extractor
====================================================================
"""


def load_keys():
    keys_path = os.path.join(os.path.dirname(__file__), "captures", "exported_keys.json")
    if os.path.exists(keys_path):
        d = json.load(open(keys_path))
        return d.get("x_api_key", ""), d.get("client_secret_value", "")
    return input("x-api-key: ").strip(), input("client_secret: ").strip()


def request(method, path, api_key, client_secret, body=None, extra_headers=None):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "client_id": CLIENT_ID,
        "client_secret": client_secret,
        "App-Version": APP_VERSION,
        "x-api-key": api_key,
    }
    if extra_headers:
        headers.update(extra_headers)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} on {path}: {e.read().decode()}") from e
    except urllib.error.URLError as e:
        # Covers DNS failures, no route to host, connection refused, etc. - anything
        # that isn't an HTTP error response, which almost always means no internet
        # connection rather than a Tata-side problem. Without this, the raw message
        # (e.g. "<urlopen error [Errno -3] Temporary failure in name resolution>")
        # leaked straight to the user, which looks like a crash rather than a
        # recognizable "you're offline" message.
        raise RuntimeError(
            "No internet connection. Check your network and try again."
        ) from e


def find_vins(obj):
    vins = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("vehicleId", "vin", "chassisNumber") and isinstance(v, str) and len(v) == 17:
                if v not in vins:
                    vins.append(v)
            else:
                vins.extend(find_vins(v))
    elif isinstance(obj, list):
        for item in obj:
            vins.extend(find_vins(item))
    return list(dict.fromkeys(vins))


def main():
    print(BANNER)
    api_key, client_secret = load_keys()
    if not api_key or not client_secret:
        raise RuntimeError(
            "x-api-key and client_secret are both required before this script can do "
            "anything - they are not something OTP login provides. See METHODOLOGY.md "
            "in this repo for how to obtain your own."
        )
    while True:
        cc = input("Country code (without +): ").strip().lstrip("+")
        if cc.isdigit() and 1 <= len(cc) <= 3:
            cc = "+" + cc
            break
        print("[!] Enter country code only two or three digits.")
    phone = input("Phone number (10 digits): ").strip()

    r1 = request(
        "POST",
        "/mobile/customer/api/v1/check-phonenumber",
        api_key,
        client_secret,
        body={"countryCode": cc, "phone": phone, "sendOtp": True},
    )
    res1 = r1.get("results") or {}
    ref_id = res1.get("refId") or res1.get("referenceId")
    user_type = res1.get("userType") or "B2C"
    if not ref_id:
        raise RuntimeError(f"No refId returned: {r1}")
    print("\n[+] OTP sent via SMS (valid for 3 minutes).")

    r2 = None
    for _ in range(3):
        otp = input("Enter OTP: ").strip()
        try:
            r2 = request(
                "POST",
                "/mobile/customer/api/v1/verify-phone-otp",
                api_key,
                client_secret,
                body={"countryCode": cc, "phone": phone, "otp": otp, "refId": ref_id},
            )
            break
        except RuntimeError as exc:
            msg = str(exc)
            if "SSO-1051" in msg or "Incorrect OTP" in msg:
                print(f"[!] {msg.split('errorMsg')[1].split('"')[2] if 'errorMsg' in msg else 'Incorrect OTP. Please try again.'}")
                continue
            raise
    if r2 is None:
        raise RuntimeError("OTP entered incorrectly 3 times. Please exit and restart the application.")
    res2 = r2.get("results") or {}
    verifier = res2.get("codeVerifier")
    auth_code = res2.get("authCode")
    if not verifier or not auth_code:
        raise RuntimeError(f"OTP verify failed: {r2}")

    r3 = request(
        "POST",
        "/mobile/customer/api/v1/access-token",
        api_key,
        client_secret,
        body={"codeVerifier": verifier},
        extra_headers={
            "authCode": auth_code,
            "userType": user_type,
            "convertToLoyal": "false",
            "X-Request-ID": str(uuid.uuid4()),
        },
    )
    res3 = r3.get("results") or {}
    tok = res3.get("accessTokenDetails") or res3
    at = tok.get("accessToken") or tok.get("access_token")
    rt = tok.get("refreshToken") or tok.get("refresh_token")
    if not rt:
        raise RuntimeError(f"access-token did not return refreshToken. Response: {r3}")

    vins = []
    if at:
        try:
            prof = request(
                "GET",
                "/mobile/cvp/api/v1/pv/profiles/get-profile",
                api_key,
                client_secret,
                extra_headers={"Authorization": f"Bearer {at}"},
            )
            vins = find_vins(prof)
        except Exception:
            pass

    if not vins:
        raise RuntimeError("No vehicles associated with this account.")

    print("\n" + "=" * 68)
    print("  EXTRACTION COMPLETE")
    print("=" * 68)
    print(f"  Refresh Token      : {rt}")
    print(f"  Chassis No. (VIN)  : {', '.join(vins) if vins else 'No vehicles associated with this account'}")
    print(f"  x-api-key          : {api_key}")
    print(f"  client_secret      : {client_secret}")
    print("=" * 68 + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        msg = str(exc)
        if "errorMsg" in msg:
            msg = msg.split("errorMsg")[1].split('"')[2]
        print(f"\n[!] {msg}")
    # Type "close" (not Ctrl+C) to exit - Ctrl+C/Ctrl+V are copy/paste in many terminal
    # emulators, so a KeyboardInterrupt here (or an accidental Enter) used to kill the
    # whole terminal window while someone was still trying to copy the values out of it.
    print('\nType "close" and press Enter to exit (Ctrl+C is ignored, so it is safe to use for copying).')
    while True:
        try:
            answer = input().strip().lower()
        except KeyboardInterrupt:
            print('[!] Invalid input. Type "close" and press Enter to exit.')
            continue
        except EOFError:
            break
        if answer in ("close", "exit"):
            break
        print('[!] Invalid input. Type "close" and press Enter to exit.')
