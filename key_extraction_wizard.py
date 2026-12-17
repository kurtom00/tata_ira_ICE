#!/usr/bin/env python3
"""
Tata iRA — Guided One-Time Key Extraction Wizard (Linux & Windows)

Keeps all downloaded SDK, emulator, apktool, and temporary files inside a
single user-chosen workspace folder so nothing scatters across the system,
and includes a built-in cleanup option when finished.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

CMDLINE_TOOLS_URLS = {
    "Linux": "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip",
    "Windows": "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip",
}
APKTOOL_JAR_URL = (
    "https://github.com/iBotPeaches/Apktool/releases/download/v2.9.3/apktool_2.9.3.jar"
)
AVD_NAME = "tata_ira_avd"
SYSTEM_IMAGE = "system-images;android-34;google_apis;x86_64"
BUILD_TOOLS_VER = "34.0.0"

KEY_EXPORT_SMALI = """\
.class public Lcom/tatamotors/oneapp/KeyExport;
.super Ljava/lang/Object;

.method public static dump(Lcom/tatamotors/oneapp/model/login/AllKeyResults;)V
    .locals 4
    if-nez p0, :cond_0
    return-void
    :cond_0
    :try_start_0
    invoke-virtual {p0}, Lcom/tatamotors/oneapp/model/login/AllKeyResults;->getX_api_key()Ljava/lang/String;
    move-result-object v0
    invoke-virtual {p0}, Lcom/tatamotors/oneapp/model/login/AllKeyResults;->getClient_secret_value()Ljava/lang/String;
    move-result-object v1

    new-instance v2, Ljava/lang/StringBuilder;
    invoke-direct {v2}, Ljava/lang/StringBuilder;-><init>()V
    const-string v3, "{\\"x_api_key\\":\\""
    invoke-virtual {v2, v3}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {v2, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    const-string v3, "\\",\\"client_secret_value\\":\\""
    invoke-virtual {v2, v3}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {v2, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    const-string v3, "\\"}"
    invoke-virtual {v2, v3}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    new-instance v3, Ljava/io/FileWriter;
    const-string v0, "/data/data/com.tatamotors.oneapp/files/exported_keys.json"
    invoke-direct {v3, v0}, Ljava/io/FileWriter;-><init>(Ljava/lang/String;)V
    invoke-virtual {v2}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v0
    invoke-virtual {v3, v0}, Ljava/io/FileWriter;->write(Ljava/lang/String;)V
    invoke-virtual {v3}, Ljava/io/FileWriter;->close()V
    :try_end_0
    .catch Ljava/lang/Exception; {:try_start_0 .. :try_end_0} :catch_0
    :catch_0
    return-void
.end method
"""


def banner(title: str) -> None:
    print(f"\n{'=' * 64}\n  {title}\n{'=' * 64}")


def check_internet(timeout: float = 3.0) -> bool:
    for host in ("1.1.1.1", "dl.google.com"):
        try:
            with socket.create_connection((host, 443), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def require_internet(context: str = "step") -> None:
    if check_internet():
        return
    if context == "emulator":
        raise RuntimeError(
            "Internet unavailable. Please enable your internet connection and restart the emulator (run Step 4 again)."
        )
    raise RuntimeError("Internet unavailable. Please check your connection and try again.")


def run(cmd: list[str], env: dict[str, str] | None = None, check: bool = True) -> int:
    print(f"$ {' '.join(cmd)}")
    proc = subprocess.run(cmd, env=env)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc.returncode


def sdk_env(workspace: Path) -> dict[str, str]:
    env = os.environ.copy()
    sdk = workspace / "android-sdk"
    avd = workspace / "avd"
    env["ANDROID_HOME"] = str(sdk)
    env["ANDROID_SDK_ROOT"] = str(sdk)
    env["ANDROID_SDK_HOME"] = str(workspace)
    env["ANDROID_AVD_HOME"] = str(avd)
    return env


def step_1_workspace_and_checks(workspace: Path) -> Path:
    banner("Step 1: System Check")
    workspace.mkdir(parents=True, exist_ok=True)
    print(f"[OK] Workspace: {workspace}")

    sys_name = platform.system()
    arch = platform.machine()
    print(f"[INFO] OS: {sys_name} ({arch})")
    if sys_name not in ("Linux", "Windows"):
        print("\033[93m[WARN] Only Linux and Windows are supported by this wizard.\033[0m")

    free_gb = shutil.disk_usage(workspace).free / (1024**3)
    if free_gb >= 8.0:
        print(f"[OK] Free disk space: {free_gb:.1f} GB (>= 8 GB recommended)")
    else:
        print(f"\033[93m[WARN] Low disk space: {free_gb:.1f} GB free (recommend >= 8 GB)\033[0m")

    java_ok = shutil.which("java") is not None and shutil.which("keytool") is not None
    if java_ok:
        print("[OK] Java & keytool found")
    else:
        print("\033[91m[FAIL] Java (JDK 11+) / keytool not found.\033[0m")
        if sys_name == "Linux":
            print("  Copy-paste: sudo apt update && sudo apt install -y openjdk-17-jdk")
        else:
            print("  Copy-paste: winget install EclipseAdoptium.Temurin.17.JDK")

    if sys_name == "Linux":
        kvm = Path("/dev/kvm")
        if kvm.exists() and os.access(kvm, os.R_OK | os.W_OK):
            print("[OK] /dev/kvm is accessible")
        else:
            print("\033[93m[WARN] /dev/kvm missing or not writable (emulator will be slow/fail).\033[0m")
            print("  Copy-paste: sudo usermod -aG kvm $USER  (then log out and back in)")
    elif sys_name == "Windows":
        print("[INFO] Ensure Windows Hypervisor Platform (WHPX) is enabled if emulator is slow.")

    if check_internet():
        print("[OK] Internet connection available")
    else:
        print("\033[91m[FAIL] Internet unavailable. Please connect to the internet before Step 2.\033[0m")

    return workspace


def download_file(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"[SKIP] Already downloaded: {dest.name}")
        return
    print(f"[DL] {url} -> {dest.name}")

    def _progress(block_num: int, block_size: int, total_size: int) -> None:
        downloaded = block_num * block_size
        if total_size > 0:
            pct = min(100.0, downloaded * 100.0 / total_size)
            mb_done = downloaded / (1024 * 1024)
            mb_total = total_size / (1024 * 1024)
            print(f"\r  {pct:5.1f}% ({mb_done:.1f} / {mb_total:.1f} MB)", end="", flush=True)
        else:
            mb_done = downloaded / (1024 * 1024)
            print(f"\r  {mb_done:.1f} MB", end="", flush=True)

    urllib.request.urlretrieve(url, dest, reporthook=_progress)
    print()


def step_2_install_tools(workspace: Path) -> None:
    banner("Step 2: Install Android SDK, Emulator & apktool")
    require_internet()
    sys_name = platform.system()
    is_win = sys_name == "Windows"
    env = sdk_env(workspace)

    sdk_dir = workspace / "android-sdk"
    tools_dir = workspace / "tools"
    avd_dir = workspace / "avd"
    for d in (sdk_dir, tools_dir, avd_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. apktool
    apktool_jar = tools_dir / "apktool.jar"
    download_file(APKTOOL_JAR_URL, apktool_jar)

    # 2. Android commandlinetools
    cmdline_latest = sdk_dir / "cmdline-tools" / "latest"
    if not cmdline_latest.exists():
        zip_path = tools_dir / "commandlinetools.zip"
        download_file(CMDLINE_TOOLS_URLS[sys_name], zip_path)
        tmp_extract = tools_dir / "cmdline_extract"
        if tmp_extract.exists():
            shutil.rmtree(tmp_extract)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmp_extract)
        cmdline_latest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_extract / "cmdline-tools"), str(cmdline_latest))
        shutil.rmtree(tmp_extract, ignore_errors=True)
        print("[OK] Installed Android commandlinetools")
    else:
        print("[SKIP] commandlinetools already installed")

    sdkmanager = str(cmdline_latest / "bin" / ("sdkmanager.bat" if is_win else "sdkmanager"))
    avdmanager = str(cmdline_latest / "bin" / ("avdmanager.bat" if is_win else "avdmanager"))

    if not is_win:
        for bin_file in (cmdline_latest / "bin").iterdir():
            bin_file.chmod(0o755)

    # Accept licenses
    print("[INFO] Accepting Android SDK licenses...")
    subprocess.run(
        [sdkmanager, "--licenses"],
        input="y\n" * 12,
        text=True,
        env=env,
        stdout=subprocess.DEVNULL,
    )

    # Install SDK packages
    packages = [
        "platform-tools",
        f"build-tools;{BUILD_TOOLS_VER}",
        "emulator",
        SYSTEM_IMAGE,
    ]
    run([sdkmanager, *packages], env=env)

    # Create AVD if missing
    avd_ini = avd_dir / f"{AVD_NAME}.ini"
    if not avd_ini.exists():
        subprocess.run(
            [
                avdmanager,
                "create",
                "avd",
                "-n",
                AVD_NAME,
                "-k",
                SYSTEM_IMAGE,
                "-d",
                "pixel_6",
                "--force",
            ],
            input="no\n",
            text=True,
            env=env,
            check=True,
        )
        print(f"[OK] Created AVD: {AVD_NAME}")
    else:
        print(f"[SKIP] AVD {AVD_NAME} already exists")


def step_3_patch_apk(workspace: Path) -> list[Path]:
    banner("Step 3: Select / Drag-and-Drop .xapk or .apk & Patch")
    is_win = platform.system() == "Windows"
    bt_dir = workspace / "android-sdk" / "build-tools" / BUILD_TOOLS_VER
    aapt2 = str(bt_dir / ("aapt2.exe" if is_win else "aapt2"))

    work_dir = workspace / "work"
    done_marker = work_dir / ".patch_done"
    existing_apks = sorted(work_dir.glob("aligned_*.apk")) if work_dir.exists() else []
    if done_marker.exists() and existing_apks:
        print(f"[SKIP] Patched, aligned, and signed APKs already exist ({len(existing_apks)} files).")
        return existing_apks
    if work_dir.exists():
        print("\033[93m[WARN] Found incomplete work folder from an interrupted run. Cleaning it up...\033[0m")
        shutil.rmtree(work_dir, ignore_errors=True)

    while True:
        raw = input("Drag and drop your Tata iRA .xapk (or .apk) here and press Enter:\n> ").strip()
        if not raw:
            print("\033[93m[WARN] No file entered. Please drag and drop a .xapk or .apk file.\033[0m")
            continue
        pkg_path = Path(raw.strip('"').strip("'")).expanduser().resolve()
        if not pkg_path.is_file():
            print(f"\033[93m[WARN] Not a valid file: {pkg_path}\033[0m")
            continue

        work_dir = workspace / "work"
        if work_dir.exists():
            shutil.rmtree(work_dir)
        work_dir.mkdir(parents=True)

        apk_files: list[Path] = []
        if pkg_path.suffix.lower() == ".xapk":
            with zipfile.ZipFile(pkg_path, "r") as zf:
                zf.extractall(work_dir / "xapk")
            apk_files = sorted((work_dir / "xapk").glob("*.apk"))
        else:
            dest = work_dir / pkg_path.name
            shutil.copy2(pkg_path, dest)
            apk_files = [dest]

        if not apk_files:
            print("\033[93m[WARN] No .apk files found inside the selected package.\033[0m")
            continue

        base_apk = next(
            (p for p in apk_files if "tatamotors" in p.name or p.name == "base.apk"),
            apk_files[0],
        )
        other_apks = [p for p in apk_files if p != base_apk]

        # Inspect real package name & version from APK metadata (ignores filename)
        badging = subprocess.run([aapt2, "dump", "badging", str(base_apk)], capture_output=True, text=True)
        pkg_m = re.search(r"package:\s+name='([^']+)'\s+versionCode='[^']*'\s+versionName='([^']*)'", badging.stdout)
        if not pkg_m:
            print("\033[93m[WARN] Could not read Android package metadata from this file.\033[0m")
            continue
        pkg_name, pkg_ver = pkg_m.group(1), pkg_m.group(2)
        if pkg_name != "com.tatamotors.oneapp":
            print(f"\033[91m[FAIL] Incompatible app: '{pkg_name}' (v{pkg_ver}). Expected Tata iRA 2.0 ('com.tatamotors.oneapp').\033[0m")
            continue

        print(f"[OK] Recognized Tata iRA 2.0 (com.tatamotors.oneapp), version {pkg_ver}")
        break

    apktool_jar = workspace / "tools" / "apktool.jar"
    decoded_dir = work_dir / "decoded"
    run(["java", "-jar", str(apktool_jar), "d", "-r", "-f", str(base_apk), "-o", str(decoded_dir)])

    # Inject KeyExport.smali
    key_export_path = decoded_dir / "smali_classes3" / "com" / "tatamotors" / "oneapp" / "KeyExport.smali"
    key_export_path.parent.mkdir(parents=True, exist_ok=True)
    key_export_path.write_text(KEY_EXPORT_SMALI, encoding="utf-8")

    # Find AllKeyResults assignment in smali (with multi-match guard)
    pattern = re.compile(r"(iput-object\s+(v\d+),\s+v\d+,\s+Lcom/tatamotors/oneapp/\w+;->\w+:Lcom/tatamotors/oneapp/model/login/AllKeyResults;)")
    matches: list[tuple[Path, str, re.Match[str]]] = []
    for smali_file in decoded_dir.rglob("*.smali"):
        text = smali_file.read_text(encoding="utf-8", errors="ignore")
        m = pattern.search(text)
        if m:
            matches.append((smali_file, text, m))
    if not matches:
        raise RuntimeError("Could not find AllKeyResults assignment in smali.")
    if len(matches) > 1:
        files = ", ".join(str(p.relative_to(decoded_dir)) for p, _, _ in matches)
        raise RuntimeError(f"Ambiguous smali hook: found {len(matches)} AllKeyResults matches ({files}).")
    smali_file, text, m = matches[0]
    reg = m.group(2)
    hook = f"{m.group(1)}\n    invoke-static {{{reg}}}, Lcom/tatamotors/oneapp/KeyExport;->dump(Lcom/tatamotors/oneapp/model/login/AllKeyResults;)V"
    smali_file.write_text(text.replace(m.group(1), hook, 1), encoding="utf-8")
    print(f"[OK] Patched {smali_file.relative_to(decoded_dir)}")

    # Rebuild, zipalign, sign
    patched_apk = work_dir / "base_patched.apk"
    run(["java", "-jar", str(apktool_jar), "b", str(decoded_dir), "-o", str(patched_apk)])

    bt_dir = workspace / "android-sdk" / "build-tools" / BUILD_TOOLS_VER
    zipalign = str(bt_dir / ("zipalign.exe" if is_win else "zipalign"))
    apksigner = str(bt_dir / ("apksigner.bat" if is_win else "apksigner"))

    keystore = workspace / "tools" / "debug.keystore"
    if not keystore.exists():
        run([
            "keytool", "-genkey", "-v", "-keystore", str(keystore),
            "-storepass", "android", "-alias", "androiddebugkey",
            "-keypass", "android", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "10000", "-dname", "CN=Android Debug,O=Android,C=US",
        ])

    final_apks: list[Path] = []
    for idx, apk in enumerate([patched_apk, *other_apks]):
        aligned = work_dir / f"aligned_{idx}_{apk.name}"
        run([zipalign, "-f", "-p", "4", str(apk), str(aligned)])
        run([apksigner, "sign", "--ks", str(keystore), "--ks-pass", "pass:android", str(aligned)])
        final_apks.append(aligned)

    done_marker.write_text("ok\n", encoding="utf-8")
    print("[OK] Patched, aligned, and signed all APKs.")
    return final_apks


def step_4_capture_keys(workspace: Path, apks: list[Path]) -> Path:
    banner("Step 4: Launch Emulator, Log In & Capture Keys")
    require_internet("emulator")
    is_win = platform.system() == "Windows"
    env = sdk_env(workspace)
    sdk_dir = workspace / "android-sdk"
    emulator_bin = str(sdk_dir / "emulator" / ("emulator.exe" if is_win else "emulator"))
    adb_bin = str(sdk_dir / "platform-tools" / ("adb.exe" if is_win else "adb"))

    print("[INFO] Starting emulator in background (logs -> work/emulator.log)...")
    emu_log = (workspace / "work" / "emulator.log").open("w", encoding="utf-8")
    popen_kwargs: dict = {"env": env, "stdout": emu_log, "stderr": subprocess.STDOUT}
    if is_win:
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True
    subprocess.Popen([emulator_bin, "-avd", AVD_NAME, "-no-snapshot-save"], **popen_kwargs)
    run([adb_bin, "wait-for-device"], env=env)
    print("[INFO] Waiting for Android boot to complete...")
    while True:
        res = subprocess.run([adb_bin, "shell", "getprop", "sys.boot_completed"], capture_output=True, text=True, env=env)
        if res.stdout.strip() == "1":
            break
    print("[OK] Emulator booted.")

    su_check = subprocess.run([adb_bin, "shell", "su", "0", "id"], capture_output=True, text=True, env=env)
    if su_check.returncode != 0:
        raise RuntimeError(
            "Emulator does not have 'su' root access (ensure you are using a 'google_apis' image, not 'google_apis_playstore')."
        )

    run([adb_bin, "install-multiple", "-r", *[str(a) for a in apks]], env=env)
    print("\n>>> Open 'Tata iRA' in the emulator and tap 'Register or Sign In'")
    print(">>> (no need to actually log in or enter an OTP).")
    while True:
        ans = input("Press Enter once the Sign In screen appears to CAPTURE KEYS (or 'm' for Main Menu): ").strip().lower()
        if ans == "m":
            raise KeyboardInterrupt
        res = subprocess.run(
            [adb_bin, "shell", "su", "0", "cat", "/data/data/com.tatamotors.oneapp/files/exported_keys.json"],
            capture_output=True,
            text=True,
            env=env,
        )
        if res.returncode == 0 and res.stdout.strip().startswith("{"):
            break
        print("\033[93m[WARN] Keys not ready yet — make sure you opened 'Tata iRA' in the emulator and tapped 'Register or Sign In'.\033[0m")

    data = json.loads(res.stdout.strip())
    captures_dir = Path.cwd() / "captures"
    captures_dir.mkdir(exist_ok=True)
    out_file = captures_dir / "exported_keys.json"
    out_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    txt_file = captures_dir / "keys.txt"
    txt_file.write_text(
        f"x-api-key: {data.get('x_api_key', '')}\n"
        f"client_secret: {data.get('client_secret_value', '')}\n",
        encoding="utf-8",
    )
    if not is_win:
        out_file.chmod(0o600)
        txt_file.chmod(0o600)

    print("\n[SUCCESS] Captured keys!")
    print(f"  x-api-key:     {data.get('x_api_key', '')}")
    print(f"  client_secret: {data.get('client_secret_value', '')}")
    print(f"  Saved to:      {out_file}")
    print("\nSave these two values somewhere safe — you never need to run this extraction again!")
    return out_file


def step_5_cleanup(workspace: Path) -> None:
    banner("Step 5: Cleanup")
    ans = input(f"Delete workspace folder ({workspace}) to free disk space? [y/N]: ").strip().lower()
    if ans == "y":
        # Stop any running emulator using this workspace before deleting files
        if platform.system() == "Windows":
            subprocess.run(["taskkill", "/F", "/IM", "qemu-system-x86_64.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.run(["pkill", "-f", AVD_NAME], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        size_bytes = sum(f.stat().st_size for f in workspace.rglob("*") if f.is_file()) if workspace.exists() else 0
        shutil.rmtree(workspace, ignore_errors=True)
        freed_gb = size_bytes / (1024**3)
        print(f"[OK] Deleted {workspace} (freed {freed_gb:.2f} GB)")
    else:
        print(f"[INFO] Kept {workspace}")

    captures_dir = Path.cwd() / "captures"
    json_file = captures_dir / "exported_keys.json"
    txt_file = captures_dir / "keys.txt"
    if ans == "y" and json_file.exists():
        json_file.unlink()
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    DIM = "\033[2m"
    RESET = "\033[0m"
    if txt_file.exists():
        print(f"\n{GREEN}Your captured keys are saved in: {txt_file}{RESET}")

    print(f"{YELLOW}You can also delete your downloaded .xapk / .apk file now (or keep it if you want).{RESET}")

    print(f"\n{YELLOW}Note: If you installed Java (JDK) system-wide just for this setup, you can remove it with:{RESET}")
    if platform.system() == "Windows":
        print(f"{DIM}  winget uninstall EclipseAdoptium.Temurin.17.JDK{RESET}")
    else:
        print(f"{DIM}  sudo apt remove --purge -y openjdk-17-jdk && sudo apt autoremove -y{RESET}")


def workspace_status(workspace: Path) -> dict[str, bool]:
    sdk = workspace / "android-sdk"
    return {
        "apktool": (workspace / "tools" / "apktool.jar").exists(),
        "cmdline": (sdk / "cmdline-tools" / "latest").exists(),
        "sdk_pkgs": (sdk / "platform-tools").exists() and (sdk / "emulator").exists(),
        "avd": (workspace / "avd" / f"{AVD_NAME}.ini").exists(),
        "patched": any((workspace / "work").glob("aligned_*.apk")) if (workspace / "work").exists() else False,
        "keys": (Path.cwd() / "captures" / "keys.txt").exists()
        or (Path.cwd() / "captures" / "exported_keys.json").exists(),
    }


def main_menu(workspace: Path) -> None:
    while True:
        st = workspace_status(workspace)
        banner(f"Tata iRA Setup Wizard — Main Menu ({workspace.name})")
        print("Detected status:")
        print(f"  [{'OK' if st['apktool'] else '--'}] apktool.jar")
        print(f"  [{'OK' if st['cmdline'] else '--'}] Android commandlinetools")
        print(f"  [{'OK' if st['sdk_pkgs'] else '--'}] SDK packages (platform-tools, emulator, system image)")
        print(f"  [{'OK' if st['avd'] else '--'}] Emulator AVD ({AVD_NAME})")
        print(f"  [{'OK' if st['patched'] else '--'}] Patched APKs")
        print(f"  [{'OK' if st['keys'] else '--'}] Captured keys (captures/keys.txt)")
        print("\nOptions:")
        print("  1. Run / Continue Guided Setup")
        print("  2. Step 1: System Check")
        print("  3. Step 2: Install Android SDK, Emulator & apktool")
        print("  4. Step 3: Patch .xapk / .apk")
        print("  5. Step 4: Launch Emulator & Capture Keys")
        print("  6. Step 5: Undo / Clean Up Workspace")
        print("  0. Exit")

        choice = input("\nSelect an option [1]: ").strip() or "1"
        try:
            if choice == "1":
                step_1_workspace_and_checks(workspace)
                if input("\nPress Enter to continue to Step 2 (or 'm' for Main Menu): ").strip().lower() == "m":
                    continue
                step_2_install_tools(workspace)
                if input("\nPress Enter to continue to Step 3 (or 'm' for Main Menu): ").strip().lower() == "m":
                    continue
                apks = step_3_patch_apk(workspace)
                if input("\nPress Enter to continue to Step 4 (or 'm' for Main Menu): ").strip().lower() == "m":
                    continue
                step_4_capture_keys(workspace, apks)
                if input("\nPress Enter to continue to Step 5 Cleanup (or 'm' for Main Menu): ").strip().lower() == "m":
                    continue
                step_5_cleanup(workspace)
                input("\nPress Enter to return to Main Menu...")
            elif choice == "2":
                step_1_workspace_and_checks(workspace)
                input("\nPress Enter to return to Main Menu...")
            elif choice == "3":
                step_2_install_tools(workspace)
                input("\nPress Enter to return to Main Menu...")
            elif choice == "4":
                step_3_patch_apk(workspace)
                input("\nPress Enter to return to Main Menu...")
            elif choice == "5":
                apks = sorted((workspace / "work").glob("aligned_*.apk"))
                if not apks:
                    print("\033[93m[WARN] No patched APKs found. Run Step 3 first.\033[0m")
                else:
                    step_4_capture_keys(workspace, apks)
                input("\nPress Enter to return to Main Menu...")
            elif choice == "6":
                step_5_cleanup(workspace)
                input("\nPress Enter to return to Main Menu...")
                input("\nPress Enter to return to Main Menu...")
            elif choice == "0":
                print("Goodbye!")
                break
            else:
                print("\033[93m[WARN] Invalid option.\033[0m")
        except KeyboardInterrupt:
            print("\n[INFO] Returned to Main Menu.")
        except Exception as exc:
            print(f"\n\033[91m[ERROR] {exc}\033[0m")
            input("\nPress Enter to return to Main Menu...")


def print_welcome() -> None:
    if platform.system() == "Windows":
        os.system("")  # Enable ANSI colors in Windows terminal
    BLUE = "\033[94m"
    WHITE = "\033[97m"
    YELLOW = "\033[93m"
    GREEN = "\033[92m"
    DIM = "\033[2m"
    RESET = "\033[0m"
    print(f"""
{WHITE}        T A T A . C A R S{RESET}
{BLUE}   ▄█▄{WHITE}
{BLUE}   ▀█▀{WHITE}  ████▄   ▄█████▄
{WHITE}   ███  ██  ▀   ██   ██
{WHITE}   ███  ██      ██   ██
{WHITE}   ███  ██      ▀█████▀█{RESET}
{YELLOW}  One-Time Key Extraction Wizard (Linux & Windows){RESET}
{DIM}  Extracts x-api-key & client_secret from Tata iRA 2.0 in an isolated workspace.
  No login/OTP required — just tap 'Register or Sign In', capture, and clean up.{RESET}
{GREEN}  ------------------------------------------------------------------------{RESET}""")


def main() -> None:
    try:
        print_welcome()
        default_ws = Path.cwd() / "tata_ira_workspace"
        raw = input(f"Install/workspace folder [{default_ws}]: ").strip().strip('"').strip("'")
        workspace = Path(raw).expanduser().resolve() if raw else default_ws.resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        main_menu(workspace)
    except KeyboardInterrupt:
        print("\nCancelled by user.")
        sys.exit(1)


if __name__ == "__main__":
    main()
