"""A one-page HTML report to share. Hardware addresses are partly hidden."""
from datetime import datetime
from html import escape


def hide(mac):
    return mac[:8] + ":xx:xx:xx" if mac else "—"


def table(rows, header=None):
    head = "<tr>" + "".join(f"<th>{escape(h)}</th>" for h in header) + "</tr>" if header else ""
    body = "".join("<tr>" + "".join(f"<td>{escape('—' if c is None else str(c))}</td>" for c in row) + "</tr>"
                   for row in rows)
    return f"<table>{head}{body}</table>"


def build(link, address, findings, speed, timings, places, events, networks):
    sections = [
        "<h2>Connection</h2>" + table([
            ("Network", link["ssid"]), ("Access point (BSSID)", hide(link["bssid"])),
            ("Signal", f"{link['rssi']:.0f} dBm" if link["rssi"] is not None else None),
            ("Band and channel", f"{link['band']}, channel {link['channel']}"),
            ("Standard", f"{link['generation']} ({link['radio']})"),
            ("Link rate down / up", f"{link['rx_mbps']} / {link['tx_mbps']} Mbps"),
            ("Security", link["authentication"]),
            ("IP address", (address.get("subnet") or {}).get("cidr")),
            ("Gateway", address.get("gateway"))]),
        "<h2>Findings</h2>" + table(
            [({"bad": "Problem", "warn": "Attention", "good": "OK"}[f["level"]], f["title"], f["detail"], f["fix"])
             for f in findings], ["Status", "Finding", "Evidence", "Suggested action"]),
    ]
    if speed:
        sections.append("<h2>Speed</h2>" + table([
            ("Download", f"{speed['download']} Mbps"), ("Upload", f"{speed['upload']} Mbps"),
            ("Latency idle", f"{speed['idle_ms']} ms"), ("Latency while downloading", f"{speed['busy_ms']} ms")]))
    if timings:
        sections.append("<h2>Web request timing (ms)</h2>" + table(
            [(t["host"], t["dns"], t["tcp"], t["tls"], t["first_byte"]) for t in timings],
            ["Site", "DNS", "TCP", "TLS", "First byte"]))
    if networks:
        low = sum(1 for n in networks if n["band"].startswith("2.4"))
        sections.append(f"<h2>Surroundings</h2><p>{len(networks)} access points seen, {low} of them on 2.4 GHz. "
                        "Names are left out for privacy.</p>")
    if places:
        sections.append("<h2>Locations</h2>" + table(
            [(p["location"], p["signal"], p["router_ms"], p["internet_ms"], p["readings"]) for p in places],
            ["Place", "Signal dBm", "Router ms", "Internet ms", "Readings"]))
    if events:
        sections.append("<h2>Recent events</h2>" + table(
            [(e["date"], e["time"], e["title"]) for e in events[-15:]], ["Date", "Time", "Event"]))
    return f"""<!doctype html><meta charset="utf-8"><title>Wi-Fi Doctor report</title>
<style>body{{font:14px/1.5 'Segoe UI',system-ui,sans-serif;color:#0f172a;max-width:760px;margin:32px auto;padding:0 20px}}
h1{{margin-bottom:0}}h2{{font-size:16px;margin-top:28px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #e2e8f0;padding:6px 8px;text-align:left;vertical-align:top}}</style>
<h1>Wi-Fi Doctor report</h1><p>{datetime.now():%d %B %Y, %H:%M}</p>{''.join(sections)}"""
