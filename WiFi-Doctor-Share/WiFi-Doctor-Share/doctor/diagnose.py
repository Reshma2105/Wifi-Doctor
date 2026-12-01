"""Turn measurements into findings: what was seen, why it matters, what to do."""

# Rules of thumb chosen for this project, not standards. Change them as you learn.
WEAK_DBM = -70
FAIR_DBM = -60
SLOW_ROUTER_MS = 30
SLOW_INTERNET_MS = 100
LOSS_PERCENT = 5
CROWDED_APS = 3
BUFFERBLOAT_MS = 100
SLOW_DNS_MS = 100

ORDER = {"bad": 0, "warn": 1, "good": 2}


def finding(level, title, detail, fix=""):
    return {"level": level, "title": title, "detail": detail, "fix": fix}


def check_signal(wifi):
    rssi = wifi["rssi"]
    if rssi is None:
        return []
    if rssi < WEAK_DBM:
        return [finding("bad", "Weak signal", f"{rssi:.0f} dBm. Weak signal forces slower, sturdier modulation.",
                        "Move closer, remove obstacles, or add an access point.")]
    if rssi < FAIR_DBM:
        return [finding("warn", "Signal is only fair", f"{rssi:.0f} dBm.",
                        "Fine for browsing. Move closer for the highest data rates.")]
    return [finding("good", "Strong signal", f"{rssi:.0f} dBm.")]


def check_security(wifi):
    auth = (wifi["authentication"] or "").upper()
    if "WPA3" in auth:
        return [finding("good", "WPA3 security", wifi["authentication"])]
    if "WPA2" in auth:
        return [finding("good", "WPA2 security", f"{wifi['authentication']} with {wifi['cipher']}.",
                        "Use WPA3 if the router and every device support it.")]
    return [finding("bad", "Weak or no encryption", f"This network uses '{wifi['authentication']}'.",
                    "Switch the router to WPA2 or WPA3.")]


def check_radio(wifi):
    results = []
    adapter, radio = wifi["adapter"] or "", wifi["radio"] or ""
    newer_adapter = any(tag in adapter for tag in ("802.11ax", "Wi-Fi 6", "802.11be", "Wi-Fi 7"))
    if newer_adapter and radio in ("802.11n", "802.11ac"):
        results.append(finding("warn", "Newer laptop, older link",
                               f"Your adapter supports Wi-Fi 6 or newer, but this link runs {radio}.",
                               "Check whether the router supports 802.11ax and has it switched on."))
    if (wifi["band"] or "").startswith("2.4"):
        results.append(finding("warn", "Connected on 2.4 GHz",
                               "2.4 GHz reaches further but has few clear channels and lower rates.",
                               "If the router offers 5 GHz, try it when you are near."))
    return results


def check_channel(wifi, networks):
    if not networks:
        return []
    same = sum(1 for n in networks if n["band"] == wifi["band"] and str(n["channel"]) == wifi["channel"]
               and n["bssid"] != wifi["bssid"])
    if same >= CROWDED_APS:
        return [finding("warn", "Crowded channel", f"{same} other access points share channel {wifi['channel']}.",
                        "Devices take turns on a channel. See the Channels page for a quieter one.")]
    return [finding("good", "Channel is not crowded", f"{same} other access point(s) on channel {wifi['channel']}.")]


def check_path(router, internet):
    """Compare the first hop with the whole path to find where the trouble starts."""
    if router is None or internet is None:
        return []
    silent_router = router["loss"] == 100 and internet["loss"] < 100
    router_bad = not silent_router and (router["loss"] > LOSS_PERCENT or (router["avg"] or 0) > SLOW_ROUTER_MS)
    if internet["loss"] == 100:
        return [finding("bad", "No reply from the internet",
                        "The router replies." if router["loss"] < 100 else "The router does not reply either.",
                        "Check the router's internet light, then contact the provider.")]
    if router_bad:
        return [finding("bad", "Trouble starts on the Wi-Fi hop",
                        f"Router replies in {router['avg']} ms with {router['loss']}% loss.",
                        "Look at signal, interference and how busy the router is.")]
    results = []
    if silent_router:
        results.append(finding("warn", "Router ignores ping", "The Wi-Fi hop cannot be judged by ping."))
    if internet["loss"] > LOSS_PERCENT or (internet["avg"] or 0) > SLOW_INTERNET_MS:
        results.append(finding("bad", "Trouble is beyond the router",
                               f"Internet replies in {internet['avg']} ms with {internet['loss']}% loss.",
                               "Wi-Fi is probably not the cause. Check the line or provider."))
    elif not silent_router:
        results.append(finding("good", "Both hops respond well",
                               f"Router {router['avg']} ms, internet {internet['avg']} ms."))
    return results


def check_speed(speed):
    if not speed or speed["busy_ms"] is None or speed["idle_ms"] is None:
        return []
    added = speed["busy_ms"] - speed["idle_ms"]
    if added > BUFFERBLOAT_MS:
        return [finding("warn", "Delay jumps when the link is busy",
                        f"Latency grew by {added:.0f} ms during the download (bufferbloat).",
                        "Enable smart queue management on the router if it has it.")]
    return [finding("good", "Delay holds up under load", f"Latency changed by {added:+.0f} ms during the download.")]


def check_dns(timings):
    if not timings:
        return []
    mine = timings[0]
    if mine["ms"] is None:
        return [finding("bad", "Your DNS server did not answer", mine["server"], "Try another DNS server.")]
    if mine["ms"] > SLOW_DNS_MS:
        return [finding("warn", "Slow DNS", f"{mine['server']} took {mine['ms']} ms.",
                        "Compare with public DNS servers on the Tests page.")]
    return []


def diagnose(wifi, router=None, internet=None, networks=None, speed=None, dns=None):
    if not wifi["connected"]:
        return [finding("bad", "Not connected to Wi-Fi", "No active wireless link.", "Join a network.")]
    results = (check_signal(wifi) + check_path(router, internet) + check_channel(wifi, networks)
               + check_radio(wifi) + check_security(wifi) + check_speed(speed) + check_dns(dns))
    return sorted(results, key=lambda f: ORDER[f["level"]])
