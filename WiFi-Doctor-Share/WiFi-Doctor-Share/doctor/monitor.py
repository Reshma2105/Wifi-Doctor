"""Background recorder: one reading every few seconds, plus a log of drops, roams and spikes."""
import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from . import network, wifi
from .diagnose import WEAK_DBM

SPIKE_MS = 150
EVENT_FILE = Path(__file__).resolve().parent.parent / "logs" / "events.jsonl"


def detect_events(before, now):
    """Compare two readings. Returns a list of (level, title, detail)."""
    if before is None:
        return []
    a, b = before["wifi"], now["wifi"]
    if a["connected"] and not b["connected"]:
        return [("bad", "Disconnected", f"Lost {a['ssid']}")]
    if not b["connected"]:
        return []
    if not a["connected"]:
        return [("good", "Connected", f"Joined {b['ssid']}")]

    events = []
    if a["ssid"] != b["ssid"]:
        events.append(("warn", "Network changed", f"{a['ssid']} to {b['ssid']}"))
    elif a["bssid"] != b["bssid"]:
        events.append(("warn", "Roamed to another access point", f"{a['bssid']} to {b['bssid']}"))
    if a["channel"] != b["channel"]:
        events.append(("warn", "Channel changed", f"{a['channel']} to {b['channel']}"))
    if a["rssi"] is not None and b["rssi"] is not None:
        if a["rssi"] >= WEAK_DBM > b["rssi"]:
            events.append(("warn", "Signal turned weak", f"{b['rssi']:.0f} dBm"))
        elif b["rssi"] >= WEAK_DBM > a["rssi"]:
            events.append(("good", "Signal recovered", f"{b['rssi']:.0f} dBm"))
    slow = now["internet_ms"]
    if slow is None and before["internet_ms"] is not None:
        events.append(("bad", "Internet stopped replying", "Ping to 8.8.8.8 timed out"))
    elif slow is not None and slow > SPIKE_MS and (before["internet_ms"] or 0) <= SPIKE_MS:
        events.append(("warn", "Latency spike", f"{slow:.0f} ms to the internet"))
    return events


class Monitor:
    def __init__(self, interval=3):
        self.interval = interval
        self.location = "Desk"
        self.samples = deque(maxlen=1200)  # about an hour
        self.events = deque(maxlen=200)
        self.gateway = None
        self.lock = threading.Lock()
        if EVENT_FILE.exists():
            for line in EVENT_FILE.read_text(encoding="utf-8").splitlines()[-200:]:
                try:
                    self.events.append(json.loads(line))
                except ValueError:
                    pass

    def read(self):
        link = wifi.interface()
        router_ms = internet_ms = None
        if link["connected"]:
            if self.gateway is None:
                self.gateway = network.addressing(link["name"])["gateway"]
            if self.gateway:
                router_ms = network.ping(self.gateway, 1)["avg"]
            internet_ms = network.ping("8.8.8.8", 1)["avg"]
        else:
            self.gateway = None
        return {"time": datetime.now().strftime("%H:%M:%S"), "location": self.location, "wifi": link,
                "router_ms": router_ms, "internet_ms": internet_ms}

    def step(self):
        reading = self.read()
        with self.lock:
            before = self.samples[-1] if self.samples else None
            if before and before["wifi"]["bssid"] != reading["wifi"]["bssid"]:
                self.gateway = None  # look the router up again on the next reading
            for level, title, detail in detect_events(before, reading):
                event = {"date": datetime.now().strftime("%d %b"), "time": reading["time"],
                         "level": level, "title": title, "detail": detail}
                self.events.append(event)
                EVENT_FILE.parent.mkdir(exist_ok=True)
                with EVENT_FILE.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(event) + "\n")
            self.samples.append(reading)

    def run(self):
        while True:
            try:
                self.step()
            except Exception as error:  # keep recording even if one command fails
                print("monitor:", error)
            time.sleep(self.interval)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def snapshot(self):
        with self.lock:
            return list(self.samples), list(self.events)


def by_location(samples):
    """Average signal and latency for each place you labelled."""
    places = {}
    for sample in samples:
        if sample["wifi"]["connected"]:
            places.setdefault(sample["location"], []).append(sample)

    def mean(values):
        values = [v for v in values if v is not None]
        return round(sum(values) / len(values), 1) if values else None

    rows = [{"location": name, "readings": len(group),
             "signal": mean(s["wifi"]["rssi"] for s in group),
             "router_ms": mean(s["router_ms"] for s in group),
             "internet_ms": mean(s["internet_ms"] for s in group)}
            for name, group in places.items()]
    return sorted(rows, key=lambda r: r["signal"] if r["signal"] is not None else -999, reverse=True)
