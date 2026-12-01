"""The IP side: addressing, neighbours, ping, DNS, TCP/TLS timing, route and speed."""
import ipaddress
import re
import socket
import ssl
import struct
import threading
import time
import urllib.request

from .wifi import run

AGENT = {"User-Agent": "Mozilla/5.0 WiFiDoctor"}


# ---------- Addressing (DHCP, subnet, gateway, DNS) ----------

def parse_ipconfig(text, adapter_name):
    """The block of `ipconfig /all` that belongs to one adapter, as {field: [values]}."""
    fields, inside, last = {}, False, None
    for line in text.splitlines():
        if line and not line[0].isspace():
            inside = line.rstrip().endswith(f"adapter {adapter_name}:")
            continue
        if not inside or not line.strip():
            continue
        match = re.match(r"\s+(\S.*?)(?: ?\.)+ ?: ?(.*)$", line)
        if match:
            last = match.group(1).strip()
            fields[last] = [match.group(2).strip()] if match.group(2).strip() else []
        elif last:
            fields[last].append(line.strip())
    return fields


def addressing(adapter_name):
    fields = parse_ipconfig(run("ipconfig", "/all"), adapter_name)

    def values(key):
        return [re.sub(r"\(.*?\)", "", v).strip() for v in fields.get(key, [])]

    def first(key):
        return values(key)[0] if values(key) else None

    def ipv4(key):
        return [v for v in values(key) if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", v)]

    ip, mask = first("IPv4 Address"), first("Subnet Mask")
    return {
        "ip": ip,
        "mask": mask,
        "gateway": (ipv4("Default Gateway") or [None])[0],
        "dhcp_enabled": first("DHCP Enabled") == "Yes",
        "dhcp_server": first("DHCP Server"),
        "lease_obtained": first("Lease Obtained"),
        "lease_expires": first("Lease Expires"),
        "dns": ipv4("DNS Servers"),
        "ipv6": first("IPv6 Address"),
        "ipv6_link_local": first("Link-local IPv6 Address"),
        "subnet": subnet(ip, mask) if ip and mask else None,
    }


def subnet(ip, mask):
    net = ipaddress.ip_network(f"{ip}/{mask}", strict=False)
    return {
        "cidr": str(net),
        "prefix": net.prefixlen,
        "network": str(net.network_address),
        "broadcast": str(net.broadcast_address),
        "usable_hosts": max(net.num_addresses - 2, 0),
        "private": ipaddress.ip_address(ip).is_private,
        "ip_binary": ".".join(f"{int(o):08b}" for o in ip.split(".")),
        "mask_binary": ".".join(f"{int(o):08b}" for o in mask.split(".")),
    }


def public_ip():
    """Asks an outside service which address it sees. This is your address after NAT."""
    with urllib.request.urlopen(urllib.request.Request("https://api.ipify.org", headers=AGENT), timeout=8) as reply:
        return str(ipaddress.ip_address(reply.read().decode().strip()))


# ---------- Neighbours (ARP) ----------

def parse_arp(text):
    """Real devices from `arp -a`: multicast and broadcast entries are left out."""
    devices = []
    for ip, mac, kind in re.findall(r"^\s*(\d+\.\d+\.\d+\.\d+)\s+((?:[0-9a-f]{2}-){5}[0-9a-f]{2})\s+(\w+)",
                                    text, re.MULTILINE):
        first_octet = int(mac[:2], 16)
        if mac == "ff-ff-ff-ff-ff-ff" or first_octet & 1:  # lowest bit set means group address
            continue
        devices.append({"ip": ip, "mac": mac.replace("-", ":"), "type": kind,
                        "randomised": bool(first_octet & 2)})  # "locally administered" bit
    return devices


def devices(my_ip):
    return parse_arp(run("arp", "-a", "-N", my_ip))


# ---------- ICMP: ping and route ----------

def parse_ping(text, sent):
    times = [int(t) for t in re.findall(r"time[=<](\d+)ms", text)]
    jitter = [abs(a - b) for a, b in zip(times, times[1:])]
    return {
        "avg": round(sum(times) / len(times), 1) if times else None,
        "min": min(times) if times else None,
        "max": max(times) if times else None,
        "jitter": round(sum(jitter) / len(jitter), 1) if jitter else None,
        "loss": round(100 * (sent - len(times)) / sent),
    }


def ping(host, count=10):
    return parse_ping(run("ping", "-n", str(count), "-w", "1000", host), count)


def parse_trace(text):
    hops = []
    for line in text.splitlines():
        match = re.match(r"^\s*(\d+)\s+((?:(?:<?\d+ ms|\*)\s+){3})(.*)$", line)
        if not match:
            continue
        times = [int(t) for t in re.findall(r"(\d+) ms", match.group(2))]
        address = match.group(3).strip()
        hops.append({"hop": int(match.group(1)),
                     "ms": round(sum(times) / len(times), 1) if times else None,
                     "address": address if times else None})
    return hops


def trace(host="8.8.8.8"):
    return parse_trace(run("tracert", "-d", "-h", "15", "-w", "700", host, timeout=90))


# ---------- DNS over UDP, built by hand ----------

def dns_packet(name, query_id):
    header = struct.pack(">HHHHHH", query_id, 0x0100, 1, 0, 0, 0)  # one question, recursion wanted
    question = b"".join(bytes([len(part)]) + part.encode() for part in name.split("."))
    return header + question + b"\x00" + struct.pack(">HH", 1, 1)  # type A, class IN


def dns_time(server, name="www.google.com"):
    """Milliseconds for one DNS question to one server, or None."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        try:
            start = time.perf_counter()
            sock.sendto(dns_packet(name, 0x1234), (server, 53))
            reply, _ = sock.recvfrom(512)
        except OSError:
            return None
    return round((time.perf_counter() - start) * 1000, 1) if reply[:2] == b"\x12\x34" else None


# ---------- One HTTPS request, step by step ----------

def request_timing(host):
    """Time each stage of opening a web page: DNS, TCP handshake, TLS handshake, first byte."""
    steps = {"host": host, "dns": None, "tcp": None, "tls": None, "first_byte": None, "address": None, "error": None}
    try:
        mark = time.perf_counter()

        def lap():
            nonlocal mark
            now = time.perf_counter()
            elapsed, mark = round((now - mark) * 1000, 1), now
            return elapsed

        address = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        steps["dns"], steps["address"] = lap(), address[0]
        with socket.create_connection(address, timeout=5) as raw:
            steps["tcp"] = lap()
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # send small packets at once
            context = ssl.create_default_context()
            mark = time.perf_counter()  # loading certificates is not part of the handshake
            with context.wrap_socket(raw, server_hostname=host) as secure:
                steps["tls"] = lap()
                secure.sendall(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
                secure.recv(1)
                steps["first_byte"] = lap()
    except OSError as error:
        steps["error"] = str(error)
    return steps


# ---------- Speed, and latency while the link is busy ----------

def _transfer(seconds, streams, one_request):
    """Run `one_request` repeatedly in parallel and return megabits per second."""
    total, lock = [0], threading.Lock()
    start = time.perf_counter()
    deadline = start + seconds

    def count(size):
        with lock:
            total[0] += size

    def worker():
        while time.perf_counter() < deadline:
            try:
                one_request(count, deadline)
            except OSError:
                return

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(streams)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(seconds + 15)
    elapsed = time.perf_counter() - start
    return round(total[0] * 8 / elapsed / 1e6, 2) if total[0] else None


def _download(count, deadline):
    request = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=10000000", headers=AGENT)
    with urllib.request.urlopen(request, timeout=8) as reply:
        while time.perf_counter() < deadline:
            chunk = reply.read(65536)
            if not chunk:
                break
            count(len(chunk))


def _upload(count, deadline):
    body = bytes(500_000)
    request = urllib.request.Request("https://speed.cloudflare.com/__up", data=body, headers=AGENT)
    with urllib.request.urlopen(request, timeout=10) as reply:
        reply.read()
    count(len(body))


def speed_test(seconds=7):
    idle = ping("8.8.8.8", 5)
    loaded = {}
    probe = threading.Thread(target=lambda: loaded.update(ping("8.8.8.8", seconds)), daemon=True)
    probe.start()
    down = _transfer(seconds, 4, _download)
    probe.join()
    up = _transfer(seconds, 3, _upload)
    return {"download": down, "upload": up, "idle_ms": idle["avg"], "busy_ms": loaded.get("avg")}
