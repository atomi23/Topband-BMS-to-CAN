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
  __data.ts = Date.UTC(2026, 10, 29, 18, 30) / 1000;
  toggleView();
}, 2500);
setTimeout(() => {
  __capture('list');
  document.body.setAttribute('data-probe', JSON.stringify({views: __views, errors: __errors}));
}, 3500);
</script>"""


def firmware_data(text, build, partial=False, sd_cases=False):
    parts = [
        re.search(r"^#define BOARD_\w+", text, re.M).group(),
        re.search(r"^#if defined\(BOARD_LILYGO\).*?^#endif", text, re.M | re.S).group(),
        re.search(r"^const char \*FW_VERSION = .*;$", text, re.M).group(),
        re.search(r"^  struct DailyEnergy \{.*?^  \} daily_energy = [^\n]*;$", text, re.M | re.S).group(),
        re.search(r"^String jsonEscape\(.*?^}", text, re.M | re.S).group(),
        re.search(r"^void handleData\(\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void updateHistory\(\) .*", text, re.M).group(),
        re.search(r"^void initSD\(\) \{.*?^}", text, re.M | re.S).group(),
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


def browser_probe(page, html, data):
    page.write_text(html.replace("<head>", "<head>" + PROBE % data, 1))
    dom = subprocess.check_output([chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                                   "--window-size=1440,900",
                                   f"--user-data-dir={page.parent / 'chrome'}", "--virtual-time-budget=5000",
                                   "--dump-dom", page.as_uri()], text=True, stderr=subprocess.DEVNULL,
                                  env={**os.environ, "TZ": "UTC"})
    return json.loads(re.search(r'data-probe="([^"]*)"', dom).group(1).replace("&quot;", '"').replace("&amp;", "&"))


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
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: grid/list pack cards, relative then clock labels, fresh history draws only measured samples")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-offline-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
