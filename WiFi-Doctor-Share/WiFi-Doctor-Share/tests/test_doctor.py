"""Run with: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from doctor import diagnose, monitor, network, wifi  # noqa: E402

NETSH = """
    Name                   : Wi-Fi
    Description            : Demo 802.11ax Adapter
    Physical address       : 02:00:00:00:00:01
    State                  : connected
    SSID                   : DemoNet
    AP BSSID               : aa:bb:cc:dd:ee:01
    Band                   : 2.4 GHz
    Channel                : 1
    Radio type             : 802.11n
    Authentication         : WPA2-Personal
    Cipher                 : CCMP
    Receive rate (Mbps)    : 144.4
    Transmit rate (Mbps)   : 130
    Signal                 : 79%
    Rssi                   : -57
"""

NETWORKS = """
SSID 1 : DemoNet
    Authentication          : WPA2-Personal
    BSSID 1                 : aa:bb:cc:dd:ee:01
         Signal             : 80%
         Radio type         : 802.11n
         Band               : 2.4 GHz
         Channel            : 1
         Bss Load:
             Connected Stations:         4
             Channel Utilization:        48 (18 %)
    BSSID 2                 : aa:bb:cc:dd:ee:02
         Signal             : 30%
         Band               : 2.4 GHz
         Channel            : 3
"""

IPCONFIG = """
Ethernet adapter Ethernet:

   IPv4 Address. . . . . . . . . . . : 10.0.0.9(Preferred)

Wireless LAN adapter Wi-Fi:

   DHCP Enabled. . . . . . . . . . . : Yes
   IPv4 Address. . . . . . . . . . . : 192.168.1.20(Preferred)
   Default Gateway . . . . . . . . . : fe80::1%2
                                       192.168.1.1
   DNS Servers . . . . . . . . . . . : fe80::1%2
                                       192.168.1.1
"""

ARP = """
  192.168.1.1           aa-bb-cc-00-00-01     dynamic
  192.168.1.30          36-19-4d-a7-6a-ce     dynamic
  192.168.1.255         ff-ff-ff-ff-ff-ff     static
  224.0.0.22            01-00-5e-00-00-16     static
"""


class Parsers(unittest.TestCase):
    def test_interface(self):
        link = wifi.parse_interface(NETSH)
        self.assertTrue(link["connected"])
        self.assertEqual((link["rssi"], link["bssid"], link["generation"], link["rx_mbps"]),
                         (-57, "aa:bb:cc:dd:ee:01", "Wi-Fi 4", 144.4))

    def test_interface_without_rssi_is_marked_estimated(self):
        link = wifi.parse_interface(NETSH.replace("Rssi                   : -57", ""))
        self.assertEqual((link["rssi"], link["rssi_estimated"]), (-60.5, True))

    def test_disconnected(self):
        link = wifi.parse_interface("    State : disconnected\n")
        self.assertFalse(link["connected"])
        self.assertIsNone(link["rssi"])

    def test_networks_and_scores(self):
        found = wifi.parse_networks(NETWORKS)
        self.assertEqual(len(found), 2)
        self.assertEqual((found[0]["busy"], found[0]["stations"], found[1]["ssid"]), (18, 4, "DemoNet"))
        self.assertEqual(wifi.channel_scores(found, "aa:bb:cc:dd:ee:01"), {1: 30, 6: 30, 11: 0})

    def test_band_is_inferred_on_older_windows(self):
        def without_band(text):
            return chr(10).join(line for line in text.splitlines() if "Band " not in line)

        self.assertEqual(wifi.parse_interface(without_band(NETSH))["band"], "2.4 GHz")
        self.assertEqual([n["band"] for n in wifi.parse_networks(without_band(NETWORKS))], ["2.4 GHz", "2.4 GHz"])
        self.assertEqual(wifi.band_of("36"), "5 GHz")

    def test_ipconfig_and_subnet(self):
        fields = network.parse_ipconfig(IPCONFIG, "Wi-Fi")
        self.assertEqual(fields["IPv4 Address"], ["192.168.1.20(Preferred)"])
        self.assertEqual(fields["Default Gateway"], ["fe80::1%2", "192.168.1.1"])
        net = network.subnet("192.168.1.20", "255.255.255.0")
        self.assertEqual((net["cidr"], net["broadcast"], net["usable_hosts"]),
                         ("192.168.1.0/24", "192.168.1.255", 254))

    def test_arp(self):
        found = network.parse_arp(ARP)
        self.assertEqual([(d["ip"], d["randomised"]) for d in found],
                         [("192.168.1.1", True), ("192.168.1.30", True)])

    def test_ping_trace_dns(self):
        text = "time=10ms\ntime=20ms\nRequest timed out.\ntime<1ms\n"
        result = network.parse_ping(text, 4)
        self.assertEqual((result["avg"], result["loss"], result["jitter"]), (10.3, 25, 14.5))
        hops = network.parse_trace("  1     2 ms    <1 ms     3 ms  192.168.1.1\n  2     *        *        *     Request timed out.\n")
        self.assertEqual([(h["ms"], h["address"]) for h in hops], [(2.0, "192.168.1.1"), (None, None)])
        self.assertEqual(network.dns_packet("a.io", 1)[12:], b"\x01a\x02io\x00\x00\x01\x00\x01")


class Rules(unittest.TestCase):
    def titles(self, link, **extra):
        return [f["title"] for f in diagnose.diagnose(link, **extra)]

    def test_path_rules(self):
        link = wifi.parse_interface(NETSH)
        good, slow = {"avg": 3, "loss": 0}, {"avg": 300, "loss": 0}
        self.assertIn("Both hops respond well", self.titles(link, router=good, internet=good))
        self.assertIn("Trouble is beyond the router", self.titles(link, router=good, internet=slow))
        self.assertIn("Trouble starts on the Wi-Fi hop", self.titles(link, router=slow, internet=slow))
        self.assertIn("Newer laptop, older link", self.titles(link))

    def test_open_network_is_a_problem(self):
        link = {**wifi.parse_interface(NETSH), "authentication": "Open"}
        self.assertEqual(diagnose.diagnose(link)[0]["title"], "Weak or no encryption")

    def test_events(self):
        link = wifi.parse_interface(NETSH)
        before = {"wifi": link, "internet_ms": 30}
        roamed = {"wifi": {**link, "bssid": "aa:bb:cc:dd:ee:02", "rssi": -75}, "internet_ms": 400}
        self.assertEqual([e[1] for e in monitor.detect_events(before, roamed)],
                         ["Roamed to another access point", "Signal turned weak", "Latency spike"])
        down = {"wifi": {**link, "connected": False}, "internet_ms": None}
        self.assertEqual(monitor.detect_events(before, down)[0][1], "Disconnected")


if __name__ == "__main__":
    unittest.main()
