"use strict";
const $ = (selector) => document.querySelector(selector);
// Network names come from strangers, so everything shown as HTML goes through esc().
const esc = (value) => String(value ?? "—").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const unit = (value, suffix) => (value === null || value === undefined ? "—" : `${value} ${suffix}`);
const LABEL = { good: "OK", warn: "Attention", bad: "Problem" };
const ACCENT = "#3047ec", SECOND = "#d9730d";

async function api(path, post = false, body) {
  const reply = await fetch(path, post ? { method: "POST", headers: { "X-App": "wifi-doctor" }, body } : {});
  const data = await reply.json();
  if (data.error) throw new Error(data.error);
  return data;
}

/* ---------- charts ---------- */
function lineChart(box, times, series, { min, max, suffix, bands = [] }) {
  const width = box.clientWidth || 600, height = 190, left = 38, bottom = 20;
  if (!times.length) return;
  const x = (i) => left + (times.length === 1 ? 0 : (i / (times.length - 1)) * (width - left - 6));
  const y = (v) => 6 + (1 - (Math.min(max, Math.max(min, v)) - min) / (max - min)) * (height - bottom - 6);
  let svg = bands.map((b) => `<rect x="${left}" y="${y(b.to)}" width="${width - left}" height="${y(b.from) - y(b.to)}" fill="${b.fill}"/>
    <text x="${width - 4}" y="${y(b.to) + 13}" text-anchor="end">${b.name}</text>`).join("");
  for (let i = 0; i <= 4; i++) {
    const v = min + ((max - min) * i) / 4;
    svg += `<line x1="${left}" x2="${width}" y1="${y(v)}" y2="${y(v)}" stroke="#e4e7ef"/>
      <text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`;
  }
  for (const s of series) {
    let path = "", pen = false;
    s.values.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      path += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
      pen = true;
    });
    svg += `<path d="${path}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>`;
    const last = s.values.length - 1;
    if (s.values[last] !== null) svg += `<circle cx="${x(last)}" cy="${y(s.values[last])}" r="4" fill="${s.color}" stroke="#fff" stroke-width="2"/>`;
  }
  svg += `<text x="${left}" y="${height - 3}">${times[0]}</text><text x="${width}" y="${height - 3}" text-anchor="end">${times[times.length - 1]}</text>
    <line class="cross" y1="6" y2="${height - bottom}" stroke="#667085" stroke-dasharray="3 3" visibility="hidden"/>`;
  box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" height="${height}">${svg}</svg><div class="tip" hidden></div>`;

  box.onmousemove = (event) => {
    const offset = event.clientX - box.getBoundingClientRect().left;
    const i = Math.max(0, Math.min(times.length - 1, Math.round(((offset - left) / (width - left - 6)) * (times.length - 1))));
    const tip = box.querySelector(".tip"), cross = box.querySelector(".cross");
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.style.left = `${Math.max(70, Math.min(width - 70, x(i)))}px`;
    tip.textContent = `${times[i]}  ` + series.map((s) => `${s.name} ${s.values[i] ?? "—"} ${suffix}`).join("  ·  ");
  };
  box.onmouseleave = () => { box.querySelector(".tip").hidden = true; box.querySelector(".cross").setAttribute("visibility", "hidden"); };
}

function gauge(rssi, estimated) {
  const share = rssi === null ? 0 : Math.max(0, Math.min(1, (rssi + 90) / 60)); // -90 dBm to -30 dBm
  const [word, color] = rssi === null ? ["No signal", "#667085"] : rssi >= -50 ? ["Excellent", "#067647"]
    : rssi >= -60 ? ["Good", "#067647"] : rssi >= -70 ? ["Fair", "#b54708"] : ["Weak", "#b42318"];
  const arc = "M20,110 A90,90 0 0 1 200,110";
  $("#gauge").innerHTML = `<svg viewBox="0 0 220 150" role="img" aria-label="Signal ${rssi} dBm, ${word}">
    <path d="${arc}" fill="none" stroke="#e4e7ef" stroke-width="16" stroke-linecap="round"/>
    <path d="${arc}" fill="none" stroke="${color}" stroke-width="16" stroke-linecap="round" pathLength="100" stroke-dasharray="${share * 100} 100"/>
    <text x="110" y="92" text-anchor="middle" style="font-size:38px;font-weight:700;fill:#101828">${rssi === null ? "—" : Math.round(rssi)}</text>
    <text x="110" y="112" text-anchor="middle">dBm${estimated ? " (estimated)" : ""}</text>
    <text x="110" y="142" text-anchor="middle" style="font-size:16px;font-weight:700;fill:${color}">${word}</text>
    <text x="20" y="132" text-anchor="middle">-90</text><text x="200" y="132" text-anchor="middle">-30</text></svg>`;
}

/* ---------- overview and log (refreshed every 3 s) ---------- */
function findingRows(list) {
  return list.map((f) => `<div class="row"><span class="tag ${f.level}">${LABEL[f.level]}</span>
    <div><b>${esc(f.title)}</b><p>${esc(f.detail)}</p>${f.fix ? `<p class="fix">${esc(f.fix)}</p>` : ""}</div></div>`).join("");
}

function table(head, rows, classes = []) {
  return `<div class="scroll"><table><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr>${rows
    .map((r, i) => `<tr class="${classes[i] || ""}">${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</table></div>`;
}

let latest = null;
function showLive(data) {
  latest = data;
  const now = data.now;
  if (!now) return;
  const link = now.wifi;
  $("#status").textContent = link.connected ? link.ssid : "Not connected";
  $("#status").className = `pill ${link.connected ? "good" : "bad"}`;
  if (document.activeElement !== $("#location")) $("#location").value = data.location;

  const problems = data.findings.filter((f) => f.level !== "good");
  const top = problems[0] || data.findings[0];
  const level = top ? top.level : "good";
  const verdict = $("#verdict");
  verdict.className = `verdict panel ${level}`;
  verdict.innerHTML = `<div class="mark">${level === "good" ? "✓" : "!"}</div><div>
    <div class="big">${problems.length ? esc(top.title) : "Connection looks healthy"}</div>
    <p>${problems.length ? `${esc(top.detail)} ${top.fix ? esc(top.fix) : ""}` : "No problems in the checks run so far."}</p></div>`;

  gauge(link.rssi, link.rssi_estimated);
  $("#vitals").innerHTML = [
    ["Link rate", unit(link.rx_mbps, "Mbps"), `${unit(link.tx_mbps, "Mbps")} upload`],
    ["Router ping", unit(now.router_ms, "ms"), "first hop"],
    ["Internet ping", unit(now.internet_ms, "ms"), "to 8.8.8.8"],
    ["Band", link.band ?? "—", `channel ${link.channel ?? "—"}`],
    ["Generation", link.generation ?? "—", link.radio ?? ""],
    ["Security", link.authentication ?? "—", link.cipher ?? ""],
  ].map(([name, value, note]) => `<div class="vital"><span>${name}</span><b>${esc(value)}</b><small>${esc(note)}</small></div>`).join("");

  if (!$("#overview").hidden) {
    const times = data.series.map((s) => s.time);
    lineChart($("#signal-chart"), times, [{ name: "Signal", color: ACCENT, values: data.series.map((s) => s.rssi) }],
      { min: -90, max: -30, suffix: "dBm", bands: [{ from: -60, to: -30, name: "good", fill: "#e7f6ee" },
        { from: -70, to: -60, name: "fair", fill: "#fdf2e3" }, { from: -90, to: -70, name: "weak", fill: "#fdecea" }] });
    const series = [{ name: "Router", color: ACCENT, values: data.series.map((s) => s.router_ms) },
      { name: "Internet", color: SECOND, values: data.series.map((s) => s.internet_ms) }];
    const peak = Math.max(40, ...series.flatMap((s) => s.values.filter((v) => v !== null)));
    lineChart($("#latency-chart"), times, series, { min: 0, max: Math.ceil(peak / 40) * 40, suffix: "ms" });
  }
  $("#findings").innerHTML = findingRows(data.findings);

  $("#places").innerHTML = table(["Location", "Signal", "Router", "Internet", "Readings"],
    data.places.map((p) => [esc(p.location), unit(p.signal, "dBm"), unit(p.router_ms, "ms"), unit(p.internet_ms, "ms"), p.readings]));
  $("#events").innerHTML = data.events.length
    ? data.events.map((e) => `<div class="row"><span class="tag ${e.level}">${esc(e.time)}</span><div><b>${esc(e.title)}</b><p>${esc(e.date)} · ${esc(e.detail)}</p></div></div>`).join("")
    : `<p class="empty">Nothing has happened yet. Drops, access point changes and latency spikes appear here.</p>`;
}

async function poll() {
  try {
    showLive(await api("/api/live"));
  } catch {
    $("#status").textContent = "Wi-Fi Doctor is not responding";
    $("#status").className = "pill bad";
  }
  setTimeout(poll, 3000);
}

/* ---------- connection path ---------- */
const facts = (pairs) => `<dl class="facts">${pairs.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;

function bits(label, binary, prefix) {
  let seen = 0, network = "", host = "";
  for (const c of binary) {
    if (seen < prefix) network += c; else host += c;
    if (c !== ".") seen++;
  }
  return `<div><span>${label}</span><b>${network}</b>${host}</div>`;
}

async function showPath() {
  const box = $("#steps");
  if (!box.innerHTML) box.innerHTML = `<p class="empty">Reading your addresses…</p>`;
  const { wifi, address: a, gateway_mac } = await api("/api/path");
  if (!wifi.connected) { box.innerHTML = `<p class="empty">Connect to Wi-Fi to see the path.</p>`; return; }
  const net = a.subnet || {};
  const steps = [
    ["Your Wi-Fi adapter", facts([["Adapter", wifi.adapter], ["MAC address", wifi.mac], ["IPv6 link-local", a.ipv6_link_local]])],
    ["Joined an access point", facts([["Network (SSID)", wifi.ssid], ["Access point (BSSID)", wifi.bssid], ["Band and channel", `${wifi.band}, channel ${wifi.channel}`], ["Standard", `${wifi.generation} (${wifi.radio})`]])],
    ["Secured the link", facts([["Authentication", wifi.authentication], ["Encryption", wifi.cipher]])],
    [a.dhcp_enabled ? "Received an address by DHCP" : "Uses a fixed address", facts([["IPv4 address", a.ip], ["DHCP server", a.dhcp_server], ["Lease obtained", a.lease_obtained], ["Lease expires", a.lease_expires], ["IPv6 address", a.ipv6 || "none assigned"]])],
    ["Worked out its subnet", facts([["Network", net.cidr], ["Subnet mask", a.mask], ["Broadcast", net.broadcast], ["Usable hosts", net.usable_hosts]])
      + (net.ip_binary ? `<div class="bits">${bits("IP", net.ip_binary, net.prefix)}${bits("Mask", net.mask_binary, net.prefix)}<div><span></span>highlighted: network part (/${net.prefix}), the rest identifies the device</div></div>` : "")],
    ["Found the gateway using ARP", facts([["Gateway IP", a.gateway], ["Gateway MAC", gateway_mac]])],
    ["Asks DNS for addresses", facts([["DNS servers", (a.dns || []).join(", ")]])],
    ["Reaches the internet through NAT", facts([["Inside your network", `${a.ip} (${net.private ? "private" : "public"})`]])
      + `<p><button id="public">Look up public address</button> <b id="public-ip"></b></p><small class="empty">Asks api.ipify.org which address it sees.</small>`],
  ];
  box.innerHTML = steps.map(([title, body]) => `<li><div class="panel"><h2>${title}</h2>${body}</div></li>`).join("");
  $("#public").onclick = async () => {
    $("#public-ip").textContent = "Asking…";
    try { $("#public-ip").textContent = `The internet sees ${(await api("/api/publicip", true)).ip}`; }
    catch (error) { $("#public-ip").textContent = `Lookup failed: ${error.message}`; }
  };
}

/* ---------- channels ---------- */
let scanData = null, band = "2.4";

function spectrum(networks, mine) {
  const range = band === "2.4" ? [-1, 15] : band === "5" ? [32, 169] : [1, 233];
  const width = 1000, height = 300, x = (c) => 40 + ((c - range[0]) / (range[1] - range[0])) * (width - 50);
  const y = (s) => height - 30 - (s / 100) * (height - 60);
  let svg = "";
  for (const s of [0, 25, 50, 75, 100]) svg += `<line x1="40" x2="${width}" y1="${y(s)}" y2="${y(s)}" stroke="#e4e7ef"/><text x="32" y="${y(s) + 4}" text-anchor="end">${s}%</text>`;
  const ticks = band === "2.4" ? [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13] : band === "5" ? [36, 52, 64, 100, 116, 132, 149, 165] : [5, 37, 69, 101, 133, 165, 197, 229];
  for (const c of ticks) svg += `<text x="${x(c)}" y="${height - 10}" text-anchor="middle">${c}</text>`;
  const half = 2; // a 20 MHz channel spans about four channel numbers; netsh does not report wider widths
  for (const n of [...networks].sort((a, b) => (a.bssid === mine) - (b.bssid === mine))) {
    const own = n.bssid === mine, color = own ? "#067647" : ACCENT;
    svg += `<path d="M${x(n.channel - half)},${y(0)} Q${x(n.channel)},${y(n.signal * 2)} ${x(n.channel + half)},${y(0)}"
      fill="${color}" fill-opacity="${own ? 0.25 : 0.07}" stroke="${color}" stroke-width="${own ? 3 : 1.5}"><title>${esc(n.ssid)} · channel ${n.channel} · ${n.signal}%</title></path>`;
    if (own) svg += `<text x="${x(n.channel)}" y="${y(n.signal) - 8}" text-anchor="middle" style="fill:#067647;font-weight:700">Your network</text>`;
  }
  return `<div class="scroll"><svg viewBox="0 0 ${width} ${height}" style="width:100%;min-width:560px">${svg}</svg></div>`;
}

function showScan() {
  if (!scanData) return;
  const { networks, wifi, scores } = scanData;
  const here = networks.filter((n) => n.band.startsWith(band) && n.channel !== null);
  const best = Object.keys(scores).reduce((a, b) => (scores[b] < scores[a] ? b : a));
  let html = "";
  if (band === "2.4" && here.length) {
    html += `<div class="scores">${Object.entries(scores).map(([c, s]) => `<div class="score ${c === best ? "best" : ""}">
      Channel ${c}${c === best ? " · quietest" : ""}<b>${s}</b><small>interference estimate, lower is better</small></div>`).join("")}</div>`;
  }
  html += `<div class="panel"><h2>${band} GHz air map <small>${here.length} access point(s)</small></h2>${here.length ? spectrum(here, wifi.bssid) : `<p class="empty">Nothing found on ${band} GHz in this scan.</p>`}</div>`;
  const rows = [...networks].sort((a, b) => b.signal - a.signal);
  html += `<div class="panel"><h2>All access points</h2>${table(["Network", "BSSID", "Signal", "Band", "Channel", "Standard", "Security", "Channel busy", "Clients"],
    rows.map((n) => [esc(n.ssid), `<span class="mono">${esc(n.bssid)}</span>`, `<span class="meter"><i style="width:${n.signal}%"></i></span>${n.signal}%`,
      esc(n.band), esc(n.channel), esc(n.radio), esc(n.security), n.busy === null ? "—" : `${n.busy}%`, esc(n.stations)]),
    rows.map((n) => (n.bssid === wifi.bssid ? "mine" : "")))}</div>`;
  $("#scan-out").innerHTML = html;
}

/* ---------- tests ---------- */
const bar = (name, value, max, suffix = "ms") => `<div class="bar-row"><span>${esc(name)}</span><div class="track">${
  value === null ? "" : `<i style="width:${Math.max(1, (value / max) * 100)}%"></i>`}</div><span>${unit(value, suffix)}</span></div>`;

const RUN = {
  async scan() { scanData = await api("/api/scan", true); showScan(); },

  async checkup() {
    const d = await api("/api/checkup", true);
    const hops = [["Router", d.router], ["Internet", d.internet]];
    const max = Math.max(1, ...d.dns.map((s) => s.ms || 0));
    $("#checkup-out").innerHTML = table(["Hop", "Average", "Fastest", "Slowest", "Jitter", "Loss"],
      hops.map(([n, h]) => [n, unit(h.avg, "ms"), unit(h.min, "ms"), unit(h.max, "ms"), unit(h.jitter, "ms"), `${h.loss}%`]))
      + `<h2 style="margin-top:18px">DNS answer time <small>first one is yours</small></h2>${d.dns.map((s) => bar(s.server, s.ms, max)).join("")}`;
  },

  async timing() {
    const { timings } = await api("/api/timing", true);
    const parts = [["dns", "DNS lookup"], ["tcp", "TCP handshake"], ["tls", "TLS handshake"], ["first_byte", "First byte"]];
    const total = (t) => parts.reduce((sum, [k]) => sum + (t[k] || 0), 0);
    const max = Math.max(1, ...timings.map(total));
    $("#timing-out").innerHTML = `<div class="chips">${parts.map(([, n], i) => `<span><i class="s${i + 1}"></i>${n}</span>`).join("")}</div>`
      + timings.map((t) => `<div class="bar-row"><span>${esc(t.host)}</span><div class="track">${parts.map(([k, n], i) =>
        t[k] ? `<i class="s${i + 1}" style="width:${(t[k] / max) * 100}%" title="${n}: ${t[k]} ms"></i>` : "").join("")}</div>
        <span>${t.error ? "failed" : `${Math.round(total(t))} ms`}</span></div>`).join("")
      + table(["Site", ...parts.map((p) => p[1])], timings.map((t) => [esc(t.host), ...parts.map(([k]) => unit(t[k], "ms"))]))
      + timings.filter((t) => t.error).map((t) => `<p class="error">${esc(t.host)}: ${esc(t.error)}</p>`).join("");
  },

  async speed() {
    const s = await api("/api/speed", true);
    const max = Math.max(s.link_mbps || 0, s.download || 0, s.upload || 0, 1);
    const delay = Math.max(s.idle_ms || 0, s.busy_ms || 0, 1);
    const share = s.link_mbps && s.download ? Math.round((s.download / s.link_mbps) * 100) : null;
    $("#speed-out").innerHTML = bar("Wi-Fi link rate", s.link_mbps, max, "Mbps") + bar("Download", s.download, max, "Mbps")
      + bar("Upload", s.upload, max, "Mbps") + `<h2 style="margin-top:18px">Latency</h2>` + bar("Idle", s.idle_ms, delay)
      + bar("While downloading", s.busy_ms, delay)
      + (share === null ? "" : `<p>The download reached <b>${share}%</b> of the Wi-Fi link rate. The rest goes to protocol overhead and shared airtime, or the limit is your internet plan.</p>`);
  },

  async trace() {
    const { hops } = await api("/api/trace", true);
    $("#trace-out").innerHTML = table(["Hop", "Address", "Time"], hops.map((h) => [h.hop, h.address ? `<span class="mono">${esc(h.address)}</span>` : "no reply", unit(h.ms, "ms")]));
  },

  async devices() {
    const d = await api("/api/devices");
    $("#devices-out").className = "panel";
    $("#devices-out").innerHTML = `<h2>${d.devices.length} neighbour(s) in the ARP table</h2>` + table(["IP address", "MAC address", "Role", "MAC type"],
      d.devices.map((x) => [x.ip, `<span class="mono">${esc(x.mac)}</span>`, x.ip === d.gateway ? `<span class="tag info">Gateway</span>` : "Device",
        x.randomised ? "Locally set (often randomised)" : "Factory assigned"]))
      + `<p class="empty">Only devices this laptop has recently exchanged traffic with appear here. It is not a full network scan.</p>`;
  },
};

async function run(name, button) {
  const out = $(`#${name}-out`);
  const label = button?.textContent;
  if (button) { button.disabled = true; button.textContent = "Working…"; }
  try {
    out.classList.remove("empty");
    await RUN[name]();
  } catch (error) {
    out.innerHTML = `<p class="error">That did not work: ${esc(error.message)}. Check that Wi-Fi is connected and Location services are on.</p>`;
  }
  if (button) { button.disabled = false; button.textContent = label; }
}

/* ---------- navigation ---------- */
function route() {
  const link = document.querySelector(`nav a[href="${location.hash}"]`) || document.querySelector("nav a");
  const page = link.getAttribute("href").slice(1);
  document.querySelectorAll("section").forEach((s) => { s.hidden = s.id !== page; });
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("on", a === link));
  $("#title").textContent = link.textContent;
  if (page === "path") showPath().catch((error) => { $("#steps").innerHTML = `<p class="error">${esc(error.message)}</p>`; });
  if (page === "devices") run("devices");
  if (page === "overview" && latest) showLive(latest);
}

document.querySelectorAll("[data-run]").forEach((b) => { b.onclick = () => run(b.dataset.run, b); });
document.querySelectorAll("#bands button").forEach((b) => {
  b.onclick = () => {
    band = b.dataset.band;
    document.querySelectorAll("#bands button").forEach((o) => o.classList.toggle("on", o === b));
    showScan();
  };
});
$("#location").onchange = (event) => api("/api/location", true, event.target.value);
window.onhashchange = route;
route();
poll();
