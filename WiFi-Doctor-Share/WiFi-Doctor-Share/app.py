"""Wi-Fi Doctor. Run `python app.py`, then open http://localhost:8600."""
import csv
import io
import json
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from doctor import network, report, wifi
from doctor.diagnose import diagnose
from doctor.monitor import Monitor, by_location

PORT = 8600
WEB = Path(__file__).resolve().parent / "web"

monitor = Monitor()
latest = {"networks": None, "speed": None, "timings": None, "dns": None, "router": None, "internet": None}


def current_address():
    link = wifi.interface()
    return link, network.addressing(link["name"]) if link["connected"] else {}


def findings():
    samples, _ = monitor.snapshot()
    link = samples[-1]["wifi"] if samples else wifi.interface()
    return diagnose(link, latest["router"], latest["internet"], latest["networks"], latest["speed"], latest["dns"])


def live():
    samples, events = monitor.snapshot()
    return {
        "now": samples[-1] if samples else None,
        "series": [{"time": s["time"], "rssi": s["wifi"]["rssi"], "router_ms": s["router_ms"],
                    "internet_ms": s["internet_ms"]} for s in samples[-60:]],
        "events": events[::-1][:60],
        "places": by_location(samples),
        "findings": findings() if samples else [],
        "location": monitor.location,
    }


def path():
    link, address = current_address()
    gateway_mac = None
    if address.get("ip"):
        gateway_mac = next((d["mac"] for d in network.devices(address["ip"]) if d["ip"] == address["gateway"]), None)
    return {"wifi": link, "address": address, "gateway_mac": gateway_mac}


def neighbours():
    _, address = current_address()
    if not address.get("ip"):
        return {"devices": []}
    return {"devices": network.devices(address["ip"]), "me": address["ip"], "gateway": address["gateway"]}


def scan():
    latest["networks"] = wifi.scan()
    link = wifi.interface()
    return {"networks": latest["networks"], "wifi": link,
            "scores": wifi.channel_scores(latest["networks"], link["bssid"])}


def checkup():
    """Ping both hops and time DNS, all at once."""
    _, address = current_address()
    gateway = address.get("gateway")
    if not gateway:
        return {"error": "No router address found. Are you connected to Wi-Fi?"}
    servers = list(dict.fromkeys(address["dns"][:1] + ["1.1.1.1", "8.8.8.8"]))
    with ThreadPoolExecutor() as pool:
        router, internet = pool.submit(network.ping, gateway), pool.submit(network.ping, "8.8.8.8")
        dns = [{"server": s, "ms": network.dns_time(s)} for s in servers]
        latest["router"], latest["internet"], latest["dns"] = router.result(), internet.result(), dns
    return {"router": latest["router"], "internet": latest["internet"], "dns": dns, "gateway": gateway,
            "findings": findings()}


def timing():
    with ThreadPoolExecutor() as pool:
        latest["timings"] = list(pool.map(network.request_timing,
                                          ["www.google.com", "www.cloudflare.com", "www.wikipedia.org"]))
    return {"timings": latest["timings"]}


def speed():
    latest["speed"] = network.speed_test()
    link = wifi.interface()
    return {**latest["speed"], "link_mbps": link["rx_mbps"]}


def readings_csv():
    samples, _ = monitor.snapshot()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["time", "location", "rssi_dbm", "band", "channel", "router_ms", "internet_ms"])
    for s in samples:
        place = s["location"]
        if place.startswith(("=", "+", "-", "@")):
            place = "'" + place  # stop spreadsheets treating it as a formula
        writer.writerow([s["time"], place, s["wifi"]["rssi"], s["wifi"]["band"], s["wifi"]["channel"],
                         s["router_ms"], s["internet_ms"]])
    return out.getvalue()


def full_report():
    link, address = current_address()
    samples, events = monitor.snapshot()
    return report.build(link, address, findings(), latest["speed"], latest["timings"], by_location(samples),
                        events, latest["networks"])


READ = {"/api/live": live, "/api/path": path, "/api/devices": neighbours}
ACTIONS = {"/api/scan": scan, "/api/checkup": checkup, "/api/timing": timing, "/api/speed": speed,
           "/api/trace": lambda: {"hops": network.trace()},
           "/api/publicip": lambda: {"ip": network.public_ip()}}


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows, reuse would let a second copy take the same port


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def log_message(self, *args):
        pass

    def local_request(self):
        """Refuse requests addressed to any other host name (protects against DNS rebinding)."""
        if self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}"):
            return True
        self.send_error(403)
        return False

    def reply(self, body, content_type="application/json", filename=None, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def answer(self, function):
        try:
            self.reply(json.dumps(function()))
        except Exception as error:
            self.reply(json.dumps({"error": str(error)}), status=500)

    def do_GET(self):
        if not self.local_request():
            return
        if self.path in READ:
            self.answer(READ[self.path])
        elif self.path == "/report":
            self.reply(full_report(), "text/html", "wifi-doctor-report.html")
        elif self.path == "/readings.csv":
            self.reply(readings_csv(), "text/csv", "wifi-doctor-readings.csv")
        else:
            super().do_GET()

    def do_POST(self):
        # The custom header means other websites cannot trigger tests on your machine.
        if not self.local_request():
            return
        if self.headers.get("X-App") != "wifi-doctor":
            self.send_error(403)
        elif self.path == "/api/location":
            length = min(int(self.headers.get("Content-Length", 0)), 200)
            name = self.rfile.read(length).decode("utf-8", "replace").strip()[:40]
            monitor.location = name or monitor.location
            self.reply(json.dumps({"location": monitor.location}))
        elif self.path in ACTIONS:
            self.answer(ACTIONS[self.path])
        else:
            self.send_error(404)


if __name__ == "__main__":
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is busy. Wi-Fi Doctor may already be running: open http://localhost:{PORT}")
    monitor.start()
    print(f"Wi-Fi Doctor is running at http://localhost:{PORT}")
    print("Keep this window open. Close it or press Ctrl+C to stop.")
    if "--open" in sys.argv:
        webbrowser.open(f"http://localhost:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
