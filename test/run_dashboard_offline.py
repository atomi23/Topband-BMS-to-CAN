#!/usr/bin/env python3
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_03_*.ino"))
chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")

# Runs before the dashboard script: serves /data from the firmware's own handleData()
# output and records cards, the chart trace and its axis before and after time sync.
PROBE = """<script>
window.__errors = [];
addEventListener('error', e => __errors.push(String(e.message)));
addEventListener('unhandledrejection', e => __errors.push(String(e.reason)));
let __strokes = 0;
let __axis = [];
let __lines = 0;
let __traceLines = 0;
const __beginPath = CanvasRenderingContext2D.prototype.beginPath;
CanvasRenderingContext2D.prototype.beginPath = function () {
  __lines = 0;
  return __beginPath.apply(this, arguments);
};
const __lineTo = CanvasRenderingContext2D.prototype.lineTo;
CanvasRenderingContext2D.prototype.lineTo = function () {
  __lines++;
  return __lineTo.apply(this, arguments);
};
const __stroke = CanvasRenderingContext2D.prototype.stroke;
CanvasRenderingContext2D.prototype.stroke = function () {
  if (this.canvas.id === 'chart' && this.strokeStyle instanceof CanvasGradient) {
    __strokes++;
    __traceLines = __lines;
  }
  return __stroke.apply(this, arguments);
};
const __fillText = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function (label) {
  if (this.canvas.id === 'chart' && this.textBaseline === 'top') __axis.push(label);
  return __fillText.apply(this, arguments);
};
const __data = %s;
window.fetch = url => Promise.resolve({
  ok: true,
  json: () => Promise.resolve(String(url).startsWith('/data') ? JSON.parse(JSON.stringify(__data)) : {}),
  text: () => Promise.resolve(''),
});
const __views = {};
function __capture(view) {
  __views[view] = {
    cards: [...document.querySelectorAll('#bmsCon > [id^="bms-"]')].map(el => el.innerText.replace(/\\s+/g, ' ').trim()),
    strokes: __strokes,
    traceLines: __traceLines,
    axis: __axis,
  };
}
setTimeout(() => {
  __capture('grid');
  __strokes = 0;
  __traceLines = 0;
  __axis = [];
  __data.ts = __data.hist_ts = Date.UTC(2026, 10, 29, 18, 30) / 1000;
  toggleView();
}, 2500);
setTimeout(() => {
  __capture('list');
  document.body.setAttribute('data-probe', JSON.stringify({views: __views, errors: __errors}));
}, 3500);
</script>"""

STALE_PROBE = """<script>
const readings = %s;
const snapshots = [];
const errors = [];
const responses = [503, 200, 503, 'network', 'bad JSON', 200];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
let polls = 0;
function capture() {
  return {
    warning: !document.getElementById('dataWarning').hidden,
    title: document.getElementById('dataWarningTitle').textContent,
    detail: document.getElementById('dataWarningDetail').textContent,
    dimmed: Number(getComputedStyle(document.getElementById('mainGrid')).opacity) < 1,
    power: document.getElementById('t-pwr').innerText
  };
}
window.fetch = url => {
  if (url !== '/data') return Promise.resolve({ok: true, text: () => Promise.resolve('')});
  const poll = polls++;
  const status = responses[poll];
  setTimeout(() => {
    snapshots.push(capture());
    if (poll === 4) {
      toggleLang();
      snapshots.push(capture());
    }
    if (poll === responses.length - 1) {
      document.body.dataset.probe = JSON.stringify({snapshots, errors});
    }
  }, 0);
  if (status === 'network') return Promise.reject(new TypeError('Failed to fetch'));
  return Promise.resolve({
    ok: status !== 503,
    status,
    json: () => Promise.resolve().then(() => {
      if (status === 'bad JSON') return JSON.parse('{invalid');
      const data = structuredClone(readings);
      if (poll === responses.length - 1) data.victron.total_power = 230;
      return data;
    })
  });
};
</script>"""

# /data stalls from the second poll on and recovers 8 s later: a hung poll must not stack
# further requests, must surface the stale warning, and must not block recovery.
HUNG_PROBE = """<script>
const readings = %s;
const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
let polls = 0, pending = 0, maxPending = 0, aborted = 0, hungAt = null, hung = null, recovered = null;
function capture() {
  return {
    pending,
    warning: !document.getElementById('dataWarning').hidden,
    dimmed: Number(getComputedStyle(document.getElementById('mainGrid')).opacity) < 1,
    power: document.getElementById('t-pwr').innerText
  };
}
window.fetch = (url, options = {}) => {
  if (url !== '/data') return Promise.resolve({ok: true, text: () => Promise.resolve('')});
  const poll = polls++;
  const now = performance.now();
  if (poll === 1) {
    hungAt = now;
    setTimeout(() => { hung = capture(); }, 7000);
  }
  if (hungAt === null || now >= hungAt + 8000) {
    if (hungAt !== null) setTimeout(() => { recovered = recovered || capture(); }, 0);
    const data = structuredClone(readings);
    if (hungAt !== null) data.victron.total_power = 230;
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(data)});
  }
  maxPending = Math.max(maxPending, ++pending);
  return new Promise((resolve, reject) => options.signal?.addEventListener('abort', () => {
    pending--;
    aborted++;
    reject(new DOMException('The operation was aborted.', 'AbortError'));
  }));
};
setTimeout(() => {
  document.body.dataset.probe = JSON.stringify({maxPending, aborted, hung, recovered, final: capture(), errors});
}, 19000);
</script>"""


def firmware_data(text, build, partial=False, sd_cases=False):
    parts = [
        re.search(r"^#define BOARD_\w+", text, re.M).group(),
        re.search(r"^#if defined\(BOARD_LILYGO\).*?^#endif", text, re.M | re.S).group(),
        re.search(r"^const char \*FW_VERSION = .*;$", text, re.M).group(),
        re.search(r"^  struct DailyEnergy \{.*?^  \} daily_energy = [^\n]*;$", text, re.M | re.S).group(),
        re.search(r"^String jsonEscape\(.*?^}", text, re.M | re.S).group(),
        re.search(r"^void handleData\(\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void updateHistory\(\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void initSD\(\) \{.*?^}", text, re.M | re.S).group(),
        *re.findall(r"^static constexpr char sdLogPath\[\] = .+;", text, re.M),
        re.search(r"^void writeLogToSD\(\) \{.*?^}", text, re.M | re.S).group(),
    ]
    append = re.search(r"^void appendSDLine\(.*?^}", text, re.M | re.S)
    if append:
        parts.insert(-1, append.group())
    (build / "dashboard_data_paths.h").write_text("\n".join(parts) + "\n")
    binary = build / "dashboard_data"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror", "-Wno-parentheses",
                    "-I", str(build), str(root / "test/dashboard_data.cpp"), "-o", str(binary)], check=True)
    args = ["sd"] if sd_cases else ["partial"] if partial else []
    return subprocess.check_output([str(binary), *args], text=True)


def dashboard_html(text):
    root_handler = re.search(r"^void handleRoot\(\) \{.*?server\.send\(200, \"text/html\", h\);", text, re.M | re.S).group()
    theme = re.search(r'else cv="([^"]*)";', root_handler).group(1)
    html = theme.join(re.findall(r'R"rawliteral\((.*?)\)rawliteral"', root_handler, re.S))
    return html.replace("%FW_TITLE%", "Topband")


def browser_probe(page, html, data, probe=PROBE, budget=5000):
    page.write_text(html.replace("<head>", "<head>" + probe % data, 1))
    dom = subprocess.check_output([chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                                   "--window-size=1440,900",
                                   f"--user-data-dir={page.parent / 'chrome'}", f"--virtual-time-budget={budget}",
                                   "--dump-dom", page.as_uri()], text=True, stderr=subprocess.DEVNULL,
                                  env={**os.environ, "TZ": "UTC"})
    return json.loads(re.search(r'data-probe="([^"]*)"', dom).group(1).replace("&quot;", '"').replace("&amp;", "&"))


def stale_failures(probe):
    empty, live, http, network, malformed, english, recovered = probe["snapshots"]
    failures = [f"stale probe script error: {error}" for error in probe["errors"]]
    if not (empty["warning"] and empty["dimmed"] and empty["power"] == "-- W"
            and empty["detail"] == "Noch keine Messwerte empfangen."):
        failures.append(f"first poll failed: expected warning without a timestamp, got {empty}")
    if live["warning"] or live["dimmed"] or live["power"] != "1500 W":
        failures.append(f"first successful poll: expected live 1500 W without a warning, got {live}")
    for cause, state in (("503", http), ("network error", network), ("malformed JSON", malformed)):
        if not (state["warning"] and state["dimmed"] and state["power"] == "1500 W"
                and state["title"] == "Keine Live-Daten" and state["detail"] == http["detail"]
                and re.fullmatch(r"Veraltete Werte · Letzter Stand: \d{2}:\d{2}:\d{2}", state["detail"])):
            failures.append(f"{cause}: expected stale 1500 W and unchanged last update, got {state}")
    if not (english["warning"] and english["dimmed"] and english["title"] == "No live data"
            and english["detail"] == "Stale values · Last updated: " + http["detail"][-8:]):
        failures.append(f"language switch while stale: expected translated warning, got {english}")
    if recovered["warning"] or recovered["dimmed"] or recovered["power"] != "230 W":
        failures.append(f"recovery: expected live 230 W without a warning, got {recovered}")
    return failures


def hung_failures(probe):
    failures = [f"hung probe script error: {error}" for error in probe["errors"]]
    if probe["maxPending"] != 1:
        failures.append(f"stalled /data: expected 1 request in flight, got {probe['maxPending']} overlapping")
    hung = probe["hung"]
    if not (hung and hung["warning"] and hung["dimmed"] and hung["power"] == "1500 W"):
        failures.append(f"stalled /data: expected stale warning over the last 1500 W reading, got {hung}")
    recovered = probe["recovered"]
    if not (recovered and not recovered["warning"] and recovered["power"] == "230 W"):
        failures.append(f"stalled /data recovery: expected live 230 W without a warning, got {recovered}")
    if probe["final"]["pending"]:
        failures.append(f"stalled /data: {probe['final']['pending']} requests still hanging after recovery")
    return failures


def check(source, build):
    text = source.read_text()
    html = dashboard_html(text)
    page = build / f"{source.stem}.html"
    data = firmware_data(text, build)
    payload = json.loads(data)
    if payload["ts"] != 0 or not any(payload["history"]):
        print(f"FAIL {source.name}: expected nonzero history with an unsynced timestamp")
        return False
    probe = browser_probe(page, html, data)
    failures = [f"script error: {error}" for error in probe["errors"]]
    for view, result in probe["views"].items():
        cards = result["cards"]
        if len(cards) != 2:
            failures.append(f"{view}: {len(cards)} pack cards instead of 2")
        else:
            if "OFF" not in cards[0]:
                failures.append(f"{view}: offline pack #0 not marked OFF: {cards[0]!r}")
            if "80%" not in cards[1]:
                failures.append(f"{view}: online pack #1 missing SOC: {cards[1]!r}")
        state, expected_labels = ("unsynced", {"0 min", "-2 h"}) if view == "grid" else ("synced", {"18:30", "16:30"})
        if result["strokes"] == 0:
            failures.append(f"{state}: power trace not drawn")
        if not expected_labels.issubset(result["axis"]):
            failures.append(f"{state}: expected axis labels {sorted(expected_labels)}, got {result['axis']}")
    partial = firmware_data(text, build, partial=True)
    history = json.loads(partial)["history"]
    if any(value is not None for value in history[:-3]) or history[-3:] != [1200, 0, -800]:
        failures.append("fresh boot: history must distinguish unrecorded slots from a measured zero")
    partial_probe = browser_probe(page, html, partial)
    failures.extend(f"fresh boot script error: {error}" for error in partial_probe["errors"])
    result = partial_probe["views"]["grid"]
    if not result["strokes"] or result["traceLines"] != 2:
        failures.append(f"fresh boot: expected a trace joining 3 measured samples, got {result['traceLines']} line segments")
    failures.extend(stale_failures(browser_probe(page, html, data, STALE_PROBE, 13000)))
    failures.extend(hung_failures(browser_probe(page, html, data, HUNG_PROBE, 20000)))
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: grid/list pack cards, relative then clock labels, fresh history draws only measured samples")
    print(f"PASS {source.name}: empty state, HTTP/network/JSON failures hold the last reading and timestamp, translated warning, recovery")
    print(f"PASS {source.name}: stalled /data keeps one request in flight, times out to the stale warning, recovers")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-offline-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
