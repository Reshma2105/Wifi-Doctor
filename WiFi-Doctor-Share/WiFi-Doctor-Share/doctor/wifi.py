"""The radio side: current Wi-Fi link and nearby access points (via `netsh` and Windows' wlanapi)."""
import ctypes
import re
import subprocess
import time
from ctypes import wintypes

GENERATIONS = {"802.11b": "Wi-Fi 1", "802.11a": "Wi-Fi 2", "802.11g": "Wi-Fi 3", "802.11n": "Wi-Fi 4",
               "802.11ac": "Wi-Fi 5", "802.11ax": "Wi-Fi 6", "802.11be": "Wi-Fi 7"}


def run(*command, timeout=60):
    """Run a Windows command and return its text output."""
    return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def band_of(channel):
    """Older Windows does not print the band, so infer it from the channel number."""
    if channel is None:
        return None
    return "2.4 GHz" if int(channel) <= 14 else "5 GHz"


def _number(value):
    match = re.search(r"-?\d+(?:\.\d+)?", value or "")
    return float(match.group()) if match else None


def parse_interface(text):
    """Fields from `netsh wlan show interfaces`."""
    def field(name):
        match = re.search(rf"^\s*{name}\s*:\s*(.+?)\s*$", text, re.MULTILINE)
        return match.group(1) if match else None

    quality = _number(field("Signal"))
    rssi = _number(field("Rssi"))
    estimated = rssi is None and quality is not None
    if estimated:
        rssi = quality / 2 - 100  # older Windows gives only a percentage; this is a rough conversion
    radio = field("Radio type")
    return {
        "connected": field("State") == "connected",
        "name": field("Name"),
        "adapter": field("Description"),
        "mac": field("Physical address"),
        "ssid": field("SSID"),
        "bssid": field("(?:AP )?BSSID"),
        "rssi": rssi,
        "rssi_estimated": estimated,
        "quality": quality,
        "band": field("Band") or band_of(field("Channel")),
        "channel": field("Channel"),
        "radio": radio,
        "generation": GENERATIONS.get(radio, radio),
        "authentication": field("Authentication"),
        "cipher": field("Cipher"),
        "rx_mbps": _number(field(r"Receive rate \(Mbps\)")),
        "tx_mbps": _number(field(r"Transmit rate \(Mbps\)")),
    }


def interface():
    return parse_interface(run("netsh", "wlan", "show", "interfaces"))


def parse_networks(text):
    """One entry per access point (BSSID) from `netsh wlan show networks mode=bssid`."""
    found, ssid, security, row = [], "", "", None
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if re.fullmatch(r"SSID \d+", key):
            ssid, security, row = value or "(hidden)", "", None
        elif key == "Authentication":
            security = value
        elif re.fullmatch(r"BSSID \d+", key):
            row = {"ssid": ssid, "bssid": value, "signal": 0, "band": "", "channel": None,
                   "radio": "", "security": security, "busy": None, "stations": None}
            found.append(row)
        elif row is None:
            continue
        elif key == "Signal":
            row["signal"] = int(value.rstrip("%"))
        elif key == "Radio type":
            row["radio"] = value
        elif key == "Band":
            row["band"] = value
        elif key == "Channel":
            row["channel"] = int(value)
            row["band"] = row["band"] or band_of(value)
        elif key == "Connected Stations":
            row["stations"] = int(value)
        elif key == "Channel Utilization":
            percent = re.search(r"\((\d+) %\)", value)  # only some access points report this
            row["busy"] = int(percent.group(1)) if percent else None
    return found


def request_scan():
    """Ask Windows to scan now. Without this, netsh can return an old, short list."""
    class Interface(ctypes.Structure):
        _fields_ = [("guid", ctypes.c_byte * 16), ("description", ctypes.c_wchar * 256), ("state", ctypes.c_uint)]

    class InterfaceList(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("index", wintypes.DWORD), ("items", Interface * 1)]

    api = ctypes.windll.wlanapi
    handle, version = wintypes.HANDLE(), wintypes.DWORD()
    if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)) != 0:
        return
    adapters = ctypes.POINTER(InterfaceList)()
    if api.WlanEnumInterfaces(handle, None, ctypes.byref(adapters)) == 0:
        items = ctypes.cast(adapters.contents.items, ctypes.POINTER(Interface))
        for i in range(adapters.contents.count):
            api.WlanScan(handle, ctypes.byref(items[i].guid), None, None, None)
        api.WlanFreeMemory(adapters)
    api.WlanCloseHandle(handle, None)
    time.sleep(4)


def channel_scores(networks, my_bssid):
    """Rough 2.4 GHz interference estimate for channels 1, 6 and 11: add up the signal of every
    other access point whose 20 MHz channel overlaps. It ignores how much traffic each one sends."""
    return {c: sum(n["signal"] for n in networks
                   if n["band"].startswith("2.4") and n["channel"] is not None
                   and n["bssid"] != my_bssid and abs(n["channel"] - c) <= 4)
            for c in (1, 6, 11)}


def scan():
    request_scan()
    return parse_networks(run("netsh", "wlan", "show", "networks", "mode=bssid"))
