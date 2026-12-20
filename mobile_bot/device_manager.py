import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from threading import Lock

import adbutils

from .setup_adb import ADB

os.environ["ADBUTILS_ADB_PATH"] = str(ADB)
DB = Path(__file__).resolve().parents[1] / "data" / "mobile.sqlite"


def events(task=None, mode=None, message=None):
    DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
            task TEXT, mode TEXT, message TEXT)""")
        if message is not None:
            db.execute(
                "INSERT INTO events(task,mode,message) VALUES(?,?,?)",
                (task, mode, message),
            )
            return
        db.row_factory = sqlite3.Row
        return [
            dict(row)
            for row in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100")
        ]


def profiles(text):
    found = [{"id": 0, "name": "Main"}]
    for uid, name, flags in re.findall(
        r"UserInfo\{(\d+):([^}]*):([0-9a-fA-F]+)\}", text
    ):
        if int(flags, 16) & 0x20:
            found.append({"id": int(uid), "name": name or f"Work ({uid})"})
    return found


def shell(device, *args):
    result = device.shell2(list(args), timeout=12)
    if result.returncode or re.search(
        r"(?im)^(?:exception|permission denial|error:)", result.output
    ):
        raise RuntimeError(result.output[:250] or "Android command failed")
    return result.output


def usb_devices():
    return [
        item
        for item in adbutils.adb.list(extended=True)
        if item.tags.get("usb") or item.serial.startswith("emulator-")
    ]


def devices(dry=True):
    if dry:
        return [
            dict(
                serial="SIM",
                model="Simulated Android",
                state="device",
                profiles=[
                    dict(id=0, name="Main"),
                    dict(id=10, name="Shelter"),
                    dict(id=12, name="Island"),
                ],
            )
        ]
    rows = []
    try:
        attached = usb_devices()
    except Exception as exc:
        raise RuntimeError(
            "ADB unavailable. Check Android platform tools and USB authorization."
        ) from exc
    for item in attached:
        row = dict(
            serial=item.serial,
            model=item.tags.get("model", "Android"),
            state=item.state,
            profiles=[],
        )
        if item.state == "device":
            try:
                row["profiles"] = profiles(
                    shell(
                        adbutils.adb.device(serial=item.serial), "pm", "list", "users"
                    )
                )
            except Exception as exc:
                row["state"] = str(exc)
        rows.append(row)
    return rows


def connect(serial, profile=None):
    for row in devices(False):
        if row["serial"] == serial and row["state"] == "device":
            if profile is not None and profile not in [
                p["id"] for p in row["profiles"]
            ]:
                raise RuntimeError("Android profile unavailable")
            return adbutils.adb.device(serial=serial)
    raise RuntimeError("Authorize a USB phone or start an Android emulator")


def cellular(device):
    if str(getattr(device, "serial", "")).startswith("emulator-"):
        return
    if shell(device, "settings", "get", "global", "wifi_on") != "0":
        raise RuntimeError("Turn off Wi-Fi")
    status = shell(device, "dumpsys", "connectivity")
    default = re.search(r"Active default network:\s*(\d+)", status)
    if not default or not re.search(
        r"network\{" + default[1] + r"\}[^\n]*CELLULAR", status
    ):
        raise RuntimeError("Cannot verify cellular default network")
    if re.search(r"Transports:\s*VPN\b|\btype:\s*VPN\b", status):
        raise RuntimeError("Disconnect Android VPN")


def network_info(serial, dry=True):
    if dry:
        return {
            "type": "EMULATOR",
            "profiles": [0, 10, 12],
            "airplane_mode": "READY",
            "connected": True,
        }
    device = connect(serial)
    is_emulator = serial.startswith("emulator-")

    # Network type
    net_type = "EMULATOR" if is_emulator else "UNKNOWN"
    if not is_emulator:
        try:
            status = shell(device, "dumpsys", "connectivity")
            default = re.search(r"Active default network:\s*(\d+)", status)
            if default:
                net_block = re.search(r"network\{" + default[1] + r"\}[^\n]*", status)
                if net_block:
                    if "CELLULAR" in net_block.group(0):
                        net_type = "CELLULAR"
                    elif "WIFI" in net_block.group(0):
                        net_type = "WIFI"
        except RuntimeError:
            net_type = "UNKNOWN"

    # Work profiles
    users = shell(device, "pm", "list", "users")
    active_profiles = [
        p["id"]
        for line in users.splitlines()
        if "running" in line
        for p in profiles(line)
        if p["id"] != 0
    ]

    # Airplane mode
    airplane = "READY"
    if is_emulator:
        airplane = "UNSUPPORTED"
    else:
        try:
            val = shell(device, "settings", "get", "global", "airplane_mode_on").strip()
            if val != "0":
                airplane = "ON"
        except RuntimeError:
            airplane = "ERROR"

    return {
        "type": net_type,
        "profiles": active_profiles,
        "airplane_mode": airplane,
        "connected": True,
    }


def rotate(serial="SIM", dry=True, log=None):
    log = log or (lambda msg: events("rotate", "Simulation" if dry else "USB", msg))
    if dry:
        log("Simulated Airplane Mode on → wait 5 s → off. No network change.")
        return
    if serial.startswith("emulator-"):
        raise ValueError("Airplane Mode rotation requires a physical phone")
    device = connect(serial)
    cellular(device)
    if shell(device, "settings", "get", "global", "airplane_mode_on") != "0":
        raise RuntimeError("Airplane Mode must be off initially")
    log(f"{serial} · Carrier IP rotation requested")
    try:
        shell(device, "cmd", "connectivity", "airplane-mode", "enable")
        time.sleep(5)
        if shell(device, "settings", "get", "global", "airplane_mode_on") != "1":
            raise RuntimeError("Airplane Mode did not enable")
    finally:
        shell(device, "cmd", "connectivity", "airplane-mode", "disable")
        if shell(device, "settings", "get", "global", "airplane_mode_on") != "0":
            raise RuntimeError(
                "Check phone immediately. Airplane Mode may still be on."
            )
    log("Airplane Mode cycled. A new carrier IP is not guaranteed or verified.")


# Direct requests, scheduled work and USB creative capture share this registry.
_locks: dict[str, Lock] = {}
_registry = Lock()


def device_lock(serial):
    with _registry:
        return _locks.setdefault(serial, Lock())


def active_devices():
    with _registry:
        return [s for s, lock in _locks.items() if lock.locked()]


def clone_app(serial, profile_id, package, dry):
    if (
        package not in ("com.instagram.android", "com.zhiliaoapp.musically")
        or profile_id <= 0
    ):
        raise ValueError("Choose a supported app and work profile")
    if dry:
        if profile_id not in (10, 12):
            raise ValueError("Unknown simulated profile")
        return "Simulation · install-existing"
    device = connect(serial, profile_id)
    result = shell(device, "pm", "install-existing", "--user", str(profile_id), package)
    if (
        "package:" + package
        not in shell(
            device, "pm", "list", "packages", "--user", str(profile_id), package
        ).splitlines()
    ):
        raise RuntimeError("Install the app on the phone first")
    return result


def tether_interface(serial):
    """Match Android's USB-side address to a macOS DHCP gateway, never the default route."""
    import socket
    import subprocess
    import sys

    if sys.platform != "darwin" or serial.startswith("emulator-") or serial == "SIM":
        raise RuntimeError("Connect a physical phone to this Mac")
    device = connect(serial)
    cellular(device)
    interfaces = shell(device, "ip", "-o", "-4", "addr", "show")
    gateways = set(
        re.findall(r"\b(?:rndis|usb|ncm)\d+\s+inet\s+([0-9.]+)/", interfaces)
    )
    if gateways:
        for index, name in socket.if_nameindex():
            if not re.fullmatch(r"en\d+", name):
                continue
            result = subprocess.run(
                ["/usr/sbin/ipconfig", "getoption", name, "router"],
                text=True,
                capture_output=True,
                timeout=3,
            )
            if result.returncode == 0 and result.stdout.strip() in gateways:
                return index, name
    raise RuntimeError(
        "Enable Android USB tethering. macOS must recognize it as a network interface."
    )
