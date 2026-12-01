# Wi-Fi Doctor

A local Windows app that examines a Wi-Fi connection: radio signal, channels, addressing, protocols,
speed, and a log of drops and roams. Python standard library plus plain HTML, CSS and JavaScript.

## Run

Double-click `setup.bat` once, then `run.bat`. `GUIDE.html` explains the screens and terms.
By hand: `python app.py`, then open http://localhost:8600. Needs Windows 10/11, Python 3.10+,
Wi-Fi on, and Windows Location services on for scanning. Tests: `python -m unittest discover tests`.

## How it is built

| File | Job |
|---|---|
| `app.py` | Small web server on 127.0.0.1 and the API |
| `doctor/wifi.py` | Link details and scan (`netsh`, `wlanapi`) |
| `doctor/network.py` | `ipconfig`, `arp`, `ping`, `tracert`, DNS, TCP/TLS timing, speed |
| `doctor/monitor.py` | A reading every few seconds, event detection |
| `doctor/diagnose.py` | Rules that turn readings into findings |
| `doctor/report.py` | Shareable report |
| `web/` | The interface |

## What to be able to explain

| Screen | How it works | Likely question and short answer |
|---|---|---|
| Signal | RSSI in dBm from Windows | *Why negative?* Power relative to 1 mW; received power is far below it. Closer to 0 is stronger. |
| Link rate | Rate negotiated by the radio | *Why is download lower?* Preambles, acknowledgements, contention, half-duplex airtime, protocol headers, and the internet plan. |
| Channels | Scan of beacons and probe responses | *Why 1, 6, 11?* They do not overlap with 20 MHz channels on 2.4 GHz. |
| DHCP | Lease from `ipconfig /all` | *Steps?* Discover, Offer, Request, Acknowledge (DORA). |
| Subnet | IP AND mask | *What is /24?* 24 network bits, 254 usable hosts. |
| ARP | `arp -a` | *What does ARP do?* Finds the MAC address for an IPv4 address on the local link. |
| NAT | Private address inside, public outside | *Why?* Many devices share one public IPv4 address; the router tracks ports. |
| DNS | A hand-built UDP query to port 53 | *Why UDP?* One small question and answer, no connection setup needed. |
| Web timing | DNS, TCP, TLS, first byte | *TCP handshake?* SYN, SYN-ACK, ACK. |
| Ping | ICMP echo | *Does ping use ports?* No. |
| Route | `tracert` raises TTL one hop at a time | *Why do some hops not reply?* They drop or ignore the expired packets' replies. |
| Latency under load | Ping during a download | *Bufferbloat?* Oversized queues add delay when the link is full. |
| Event log | Compares each reading with the last | *Roaming?* The client moves to another BSSID of the same network. |
| Security | Authentication from Windows | *WPA2 4-way handshake?* Both sides prove they know the key and derive session keys without sending it. |

## Limits

- Windows does not report the noise floor through `netsh`, so there is no SNR.
- Channel width is not reported; the air map draws every network as 20 MHz.
- The channel score is a simple estimate of overlap, not a measure of traffic.
- Thresholds in `doctor/diagnose.py` are rules of thumb.
- The speed test uses one provider (Cloudflare), so results differ from other tests.
- The Devices page shows the ARP table, not every device on the network.
- English Windows output is assumed.

Test only networks you are allowed to use. Reports and screenshots can contain network names
and hardware addresses.

## Credits

Began as changes to [TarangWifi](https://github.com/adityajhakumar/-TarangWifi) by Aditya Kumar Jha
(Apache-2.0, see `LICENSE-TarangWifi`) and was then rewritten with new features and a new interface.
Built with AI assistance.
