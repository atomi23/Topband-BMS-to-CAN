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
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_10_*.ino"))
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

CAN_FAULT_PROBE = """<script>
const {normal, fault} = %s;
const states = {};
const errors = [];
let polls = 0;
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
function capture() {
  const alert = document.getElementById('canErr');
  return {
    visible: getComputedStyle(alert).display !== 'none',
    alert: alert.textContent,
    stale: !document.getElementById('dataWarning').hidden,
  };
}
window.fetch = url => {
  if (url !== '/data') return Promise.resolve({ok: true, text: () => Promise.resolve('')});
  const poll = polls++;
  const phase = ['live', 'outage', 'faultRecovery', 'secondOutage', 'clearRecovery'][poll];
  if (poll === 0) states.initial = capture();
  if (phase) setTimeout(() => {
    states[phase] = capture();
    if (phase === 'outage') {
      const language = document.getElementById('btnLang');
      language.click();
      states.staleEnglish = capture();
      language.click();
      states.staleGerman = capture();
    }
    if (phase === 'clearRecovery') {
      document.getElementById('btnLang').click();
      states.clearEnglish = capture();
      document.body.dataset.probe = JSON.stringify({states, errors});
    }
  }, 0);
  if (phase === 'outage' || phase === 'secondOutage') return Promise.resolve({ok: false, status: 503});
  return Promise.resolve({
    ok: true,
    json: () => Promise.resolve(structuredClone(poll < 3 ? fault : normal)),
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

# Toggling Grid/List while /data is failing must keep the last per-pack readings in the
# newly selected layout without clearing the stale warning or last-updated timestamp.
STALE_TOGGLE_PROBE = """<script>
const readings = %s;
const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
let polls = 0;
let mode = 'initial_fail';
const states = {};
function capture() {
  const nodes = [...document.querySelectorAll('#bmsCon > [id^="bms-"]')];
  return {
    warning: !document.getElementById('dataWarning').hidden,
    detail: document.getElementById('dataWarningDetail').textContent,
    dimmed: Number(getComputedStyle(document.getElementById('mainGrid')).opacity) < 1,
    btn: document.getElementById('btnView').innerText,
    classes: nodes.map(el => el.className),
    cards: nodes.map(el => el.innerText.replace(/\\s+/g, ' ').trim()),
    power: document.getElementById('t-pwr').innerText,
  };
}
function captureLanguage() {
  const pack = document.getElementById('bms-1');
  return {
    ...capture(),
    polls,
    lastUpdate: Number(lastDataUpdate),
    title: document.getElementById('dataWarningTitle').textContent,
    systemBadge: document.getElementById('sysState').textContent,
    packBadge: pack.querySelector('.pill').textContent,
    cellLabel: pack.querySelector('summary').textContent,
    readings: pack.querySelector('.stat-row').innerText,
    expanded: getComputedStyle(pack.querySelector('.b-det')).display !== 'none',
    cellsOpen: pack.querySelector('details').open,
  };
}
window.fetch = url => {
  if (url !== '/data') return Promise.resolve({ok: true, text: () => Promise.resolve('')});
  const poll = polls++;
  if (mode === 'initial_fail') {
    mode = 'live';
    return Promise.resolve({ok: false, status: 503, json: () => Promise.reject(new Error('503'))});
  }
  if (mode === 'live') {
    mode = 'fail';
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(structuredClone(readings))});
  }
  if (mode === 'fail') {
    if (!states.staleGrid) {
      setTimeout(() => {
        states.staleGrid = capture();
        document.getElementById('btnView').click();
        setTimeout(async () => {
          states.staleList = capture();
          document.querySelector('#bms-1 .list-head-grid').click();
          document.querySelector('#bms-1 summary').click();
          const language = document.getElementById('btnLang');
          states.staleGerman = captureLanguage();
          language.click();
          await new Promise(resolve => setTimeout(resolve, 0));
          states.staleEnglish = captureLanguage();
          language.click();
          await new Promise(resolve => setTimeout(resolve, 0));
          states.staleGermanAgain = captureLanguage();
          document.getElementById('btnView').click();
          setTimeout(() => {
            states.staleBackToGrid = capture();
            mode = 'recover';
          }, 50);
        }, 50);
      }, 50);
    }
    return Promise.resolve({ok: false, status: 503, json: () => Promise.reject(new Error('503'))});
  }
  const data = structuredClone(readings);
  data.victron.total_power = 230;
  data.bms[1].soc = 82;
  if (mode === 'recover') {
    mode = 'shrink';
    setTimeout(() => { states.recovered = capture(); }, 50);
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(data)});
  }
  data.bms = [data.bms[0]];
  data.config.cnt = 1;
  setTimeout(() => {
    if (!states.shrunk) {
      states.shrunk = capture();
      document.body.dataset.probe = JSON.stringify({states, errors});
    }
  }, 50);
  return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(data)});
};
</script>"""

CHART_TOGGLE_PROBE = """<script>
const readings = %s;
readings.days_in[0] = 2.5;
const states = {};
const errors = [];
let phase = 'live';
let axis = '';
let today = '';
let requests = 0;
const fillText = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function (label) {
  if (this.canvas.id === 'chart') {
    if (String(label).endsWith(' kWh')) axis = label;
    if (label === 'HEUTE' || label === 'TODAY') today = label;
  }
  return fillText.apply(this, arguments);
};
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
function capture() {
  return {
    title: document.getElementById('chartTitle').textContent,
    warning: !document.getElementById('dataWarning').hidden,
    detail: document.getElementById('dataWarningDetail').textContent,
    lastSuccess: Number(lastDataUpdate),
    axis,
    today,
    requests,
  };
}
window.fetch = url => {
  if (url !== '/data') return Promise.resolve({ok: true, text: () => Promise.resolve('')});
  requests++;
  if (phase === 'outage') return Promise.resolve({ok: false, status: 503});
  const data = structuredClone(readings);
  if (phase === 'recovery') data.days_in[0] = 5;
  return Promise.resolve({ok: true, json: () => Promise.resolve(data)});
};
setTimeout(() => {
  const canvas = document.getElementById('chart');
  const toggle = document.getElementById('chartTitle').nextElementSibling;
  const power = canvas.toDataURL();
  states.live = {...capture(), drawn: canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data.some(v => v !== 0)};
  phase = 'outage';
  setTimeout(() => {
    states.outage = {...capture(), samePower: canvas.toDataURL() === power};
    toggle.click();
    states.energy = {...capture(), samePower: canvas.toDataURL() === power};
    const readBars = () => canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height - 20).data;
    const cachedBars = readBars();
    for (const key of ['energyEnglish', 'energyGerman']) {
      document.getElementById('btnLang').click();
      states[key] = {...capture(), sameBars: readBars().every((value, i) => value === cachedBars[i])};
    }
    setTimeout(() => {
      axis = '';
      toggle.click();
      states.power = {...capture(), samePower: canvas.toDataURL() === power};
      setTimeout(() => {
        toggle.click();
        phase = 'recovery';
      }, 50);
    }, 50);
  }, 2000);
}, 2500);
setTimeout(() => {
  states.recovered = capture();
  document.body.dataset.probe = JSON.stringify({states, errors});
}, 6500);
</script>"""


def firmware_data(text, build, partial=False, sd_cases=False, web_password=None, can_fault=False):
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
    args = ["sd"] if sd_cases else ["partial"] if partial else ["can_fault"] if can_fault else []
    env = None if web_password is None else {**os.environ, "TOPBAND_TEST_WEB_PASSWORD": web_password}
    return subprocess.check_output([str(binary), *args], text=True, env=env)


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


def can_fault_failures(probe):
    failures = [f"CAN fault probe script error: {error}" for error in probe["errors"]]
    for phase, alert, stale in (
        ("initial", None, False),
        ("live", "CAN FEHLER: TX ERR", False),
        ("outage", "CAN FEHLER: TX ERR", True),
        ("staleEnglish", "CAN ERROR: TX ERR", True),
        ("staleGerman", "CAN FEHLER: TX ERR", True),
        ("faultRecovery", "CAN FEHLER: TX ERR", False),
        ("secondOutage", "CAN FEHLER: TX ERR", True),
        ("clearRecovery", None, False),
        ("clearEnglish", None, False),
    ):
        state = probe["states"].get(phase)
        if (not state or state["stale"] != stale or state["visible"] != (alert is not None)
                or (alert is not None and state["alert"] != alert)):
            failures.append(f"CAN fault {phase}: expected alert {alert!r}, stale={stale}, got {state}")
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


def stale_toggle_failures(probe):
    failures = [f"stale toggle script error: {error}" for error in probe["errors"]]
    states = probe["states"]
    stale_grid = states.get("staleGrid")
    stale_list = states.get("staleList")
    stale_back = states.get("staleBackToGrid")
    recovered = states.get("recovered")
    shrunk = states.get("shrunk")
    if not (stale_grid and stale_list and stale_back and recovered and shrunk):
        return failures + [f"stale toggle: missing states {sorted(states)}"]
    for name, state, expected_btn, expected_cls in (
        ("stale grid", stale_grid, "LIST", "card"),
        ("stale list after toggle", stale_list, "GRID", "list-item"),
        ("stale grid after toggle back", stale_back, "LIST", "card"),
    ):
        if not (state["warning"] and state["dimmed"] and state["detail"] == stale_grid["detail"]):
            failures.append(f"{name}: expected unchanged stale warning and dimmed UI, got {state}")
        if state["btn"] != expected_btn:
            failures.append(f"{name}: expected button {expected_btn!r}, got {state['btn']!r}")
        if len(state["cards"]) != 2:
            failures.append(f"{name}: expected 2 pack cards, got {len(state['cards'])} ({state['cards']})")
        else:
            if not all(expected_cls in cls.split() for cls in state["classes"]):
                failures.append(f"{name}: expected {expected_cls!r} layout classes, got {state['classes']}")
            if "OFF" not in state["cards"][0] or "80%" not in state["cards"][1]:
                failures.append(f"{name}: expected offline #0 and 80% #1, got {state['cards']}")
    if (recovered["warning"] or recovered["dimmed"] or recovered["power"] != "230 W"
            or len(recovered["cards"]) != 2 or "82%" not in recovered["cards"][1]):
        failures.append(f"stale toggle recovery: expected live 230 W and 82% #1, got {recovered}")
    if shrunk["warning"] or shrunk["dimmed"] or len(shrunk["cards"]) != 1:
        failures.append(f"reduced pack count: expected 1 live pack card, got {shrunk}")
    return failures


def stale_language_failures(probe):
    states = probe["states"]
    failures = []
    baseline = states.get("staleGerman")
    if baseline is None:
        return ["stale language: missing initial German snapshot"]
    for phase, badge, cells, offline, warning in (
        ("staleGerman", "LADEN", "Zellen", "Keine Daten", "Keine Live-Daten"),
        ("staleEnglish", "CHARGING", "Cells", "No data", "No live data"),
        ("staleGermanAgain", "LADEN", "Zellen", "Keine Daten", "Keine Live-Daten"),
    ):
        state = states.get(phase)
        if state is None:
            failures.append(f"{phase}: missing language snapshot")
            continue
        labels = (state["systemBadge"], state["packBadge"], state["cellLabel"])
        if labels != (badge, badge, cells) or offline not in state["cards"][0]:
            failures.append(f'{phase}: wrong cached labels: {labels!r}, {state["cards"][0]!r}')
        if not (state["warning"] and state["dimmed"] and state["title"] == warning
                and state["detail"].partition(": ")[2] == baseline["detail"].partition(": ")[2]):
            failures.append(f"{phase}: expected translated stale warning with unchanged displayed timestamp")
        if not (state["expanded"] and state["cellsOpen"]):
            failures.append(f"{phase}: pack or cells collapsed on language switch")
        for key in ("polls", "lastUpdate", "power", "readings"):
            if state[key] != baseline[key]:
                failures.append(f'{phase}: language switch changed {key}: {baseline[key]!r} to {state[key]!r}')
    return failures


def chart_toggle_failures(probe):
    failures = [f"chart toggle script error: {error}" for error in probe["errors"]]
    states = probe["states"]
    if set(states) != {"live", "outage", "energy", "energyEnglish", "energyGerman", "power", "recovered"}:
        return failures + [f"chart toggle: missing states, captured {sorted(states)}"]
    live, outage, energy, power, recovered = (states[key] for key in ("live", "outage", "energy", "power", "recovered"))
    if not (live["title"] == "LEISTUNG (48h)" and live["drawn"] and not live["warning"]):
        failures.append(f"chart live: expected a visible power chart without a warning, got {live}")
    if not (outage["title"] == live["title"] and outage["samePower"] and outage["warning"]
            and outage["lastSuccess"] == live["lastSuccess"]
            and re.fullmatch(r"Veraltete Werte · Letzter Stand: \d{2}:\d{2}:\d{2}", outage["detail"])):
        failures.append(f"chart outage: expected the last power chart and stale warning, got {outage}")
    if not (energy["title"] == "ENERGIE (7 Tage)" and energy["axis"] == "2.8 kWh" and not energy["samePower"]):
        failures.append(f"chart outage toggle: expected cached energy bars instead of the power trace, got {energy}")
    if energy["today"] != "HEUTE":
        failures.append(f"chart outage toggle: expected German canvas label HEUTE, got {energy['today']!r}")
    for key, title, today, detail_prefix in (
            ("energyEnglish", "ENERGY (7 Days)", "TODAY", "Stale values · Last updated: "),
            ("energyGerman", "ENERGIE (7 Tage)", "HEUTE", "Veraltete Werte · Letzter Stand: ")):
        state = states[key]
        if not (state["title"] == title and state["today"] == today and state["sameBars"]
                and state["warning"] and state["detail"] == detail_prefix + energy["detail"][-8:]
                and state["lastSuccess"] == energy["lastSuccess"] and state["requests"] == energy["requests"]):
            failures.append(f"chart outage language switch: expected {title} / {today} with the same cached bars,"
                            f" timestamp and stale warning without polling, got {state}")
    if not (power["title"] == live["title"] and power["samePower"] and power["axis"] == ""):
        failures.append(f"chart outage toggle back: expected the original power trace, got {power}")
    for name, state in (("energy", energy), ("power", power)):
        if not (state["warning"] and state["detail"] == outage["detail"] and state["lastSuccess"] == live["lastSuccess"]):
            failures.append(f"chart outage toggle to {name}: expected unchanged stale warning and timestamp, got {state}")
    if not (recovered["title"] == "ENERGIE (7 Tage)" and recovered["axis"] == "5.5 kWh"
            and not recovered["warning"] and recovered["lastSuccess"] > live["lastSuccess"]):
        failures.append(f"chart recovery: expected refreshed energy bars without a warning, got {recovered}")
    return failures


def check(source, build):
    text = source.read_text()
    html = dashboard_html(text)
    page = build / f"{source.stem}.html"
    data, fault = firmware_data(text, build, can_fault=True).splitlines()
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
    can_readings = '{"normal": ' + data + ', "fault": ' + fault + '}'
    failures.extend(can_fault_failures(browser_probe(page, html, can_readings, CAN_FAULT_PROBE, 11000)))
    failures.extend(hung_failures(browser_probe(page, html, data, HUNG_PROBE, 20000)))
    stale_toggle = browser_probe(page, html, data, STALE_TOGGLE_PROBE, 13000)
    failures.extend(stale_toggle_failures(stale_toggle))
    failures.extend(stale_language_failures(stale_toggle))
    failures.extend(chart_toggle_failures(browser_probe(page, html, data, CHART_TOGGLE_PROBE, 7500)))
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: grid/list pack cards, relative then clock labels, fresh history draws only measured samples")
    print(f"PASS {source.name}: empty state, HTTP/network/JSON failures hold the last reading and timestamp, translated warning, recovery")
    print(f"PASS {source.name}: CAN fault detail survives DE/EN switches while stale, then recovers with and without a fault")
    print(f"PASS {source.name}: stalled /data keeps one request in flight, times out to the stale warning, recovers")
    print(f"PASS {source.name}: Grid/List toggle while stale keeps cached pack cards and stale banner, then recovers")
    print(f"PASS {source.name}: DE/EN switches translate cached badges and pack labels without a poll or losing expanded details")
    print(f"PASS {source.name}: 48h / 7D toggle while stale redraws cached series without changing the warning or timestamp, then recovers")
    print(f"PASS {source.name}: DE/EN switches translate the cached 7D label without changing bars, timestamp or stale state")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-offline-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
