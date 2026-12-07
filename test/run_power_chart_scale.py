#!/usr/bin/env python3
import json
import math
import pathlib
import sys
import tempfile

from run_dashboard_offline import browser_probe, dashboard_html, firmware_data, sources

PROBE = """<script>
const {payload, scenarios} = %s;
const results = {};
const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
let current, path;
for (const [method, record] of Object.entries({
  beginPath() { path = []; },
  moveTo(x, y) { path.push(y); },
  lineTo(x, y) { path.push(y); },
  fill() { current.fill = path; },
  stroke() { if (this.getLineDash().length) current.zeroLine = path; },
  fillText(value, x, y) {
    if (this.textBaseline === 'middle') current.ticks.push([Number(value), y]);
  },
})) {
  const original = CanvasRenderingContext2D.prototype[method];
  CanvasRenderingContext2D.prototype[method] = function (...args) {
    if (current && this.canvas.id === 'chart') record.apply(this, args);
    return original.apply(this, args);
  };
}
window.fetch = url => Promise.resolve({
  ok: true,
  json: () => Promise.resolve(String(url).startsWith('/data') ? structuredClone(payload) : {}),
  text: () => Promise.resolve(''),
});
addEventListener('load', () => {
  const render = drawChart;
  drawChart = (history, ts) => {
    drawChart = render;
    for (const [name, series] of scenarios) {
      current = results[name] = {ticks: []};
      render(series ?? history, ts);
    }
    current = null;
  };
  setTimeout(() => document.body.setAttribute('data-probe', JSON.stringify({results, errors})), 2500);
});
</script>"""

LARGE_POSITIVE = [20000 + 20 * (i % 90) for i in range(960)]
CASES = [
    ("large positive", LARGE_POSITIVE, [19822, 20356, 20890, 21424, 21958]),
    ("large negative", [-value for value in LARGE_POSITIVE], [-21958, -21424, -20890, -20356, -19822]),
    ("mixed", [-12000, -6000, 0, 6000, 12000] * 192, [-14400, -7200, 0, 7200, 14400]),
    ("all zero", [0] * 960, [-100, -50, 0, 50, 100]),
]


def check(source, build):
    text = source.read_text()
    payload = json.loads(firmware_data(text, build))
    payload["history"] = LARGE_POSITIVE
    scenarios = [[name, None if series is LARGE_POSITIVE else series] for name, series, _ in CASES]
    data = json.dumps({"payload": payload, "scenarios": scenarios})
    probe = browser_probe(build / f"{source.stem}.html", dashboard_html(text), data, PROBE)
    failures = [f"script error: {error}" for error in probe["errors"]]
    for name, series, expected_ticks in CASES:
        result = probe["results"].get(name, {})
        ticks = result.get("ticks", [])
        labels = [label for label, _ in ticks]
        if labels != expected_ticks:
            failures.append(f"{name}: expected watt ticks {expected_ticks}, got {labels}")
        if len(ticks) != 5:
            continue
        bottom, top = ticks[0][1], ticks[-1][1]
        baseline = bottom if min(series) > 0 else top if max(series) < 0 else (top + bottom) / 2
        fill = result.get("fill", [])
        if not fill or min(fill) < top - 1e-6 or max(fill) > bottom + 1e-6:
            failures.append(f"{name}: area fill missing or outside the plot")
        elif not all(math.isclose(y, baseline) for y in (fill[0], fill[-1])):
            failures.append(f"{name}: area fill must close at y={baseline}, got {[fill[0], fill[-1]]}")
        zero_line = result.get("zeroLine", [])
        if min(series) <= 0 <= max(series):
            if len(zero_line) != 2 or not all(math.isclose(y, baseline) for y in zero_line):
                failures.append(f"{name}: dashed zero line must be at y={baseline}, got {zero_line}")
        elif zero_line:
            failures.append(f"{name}: drew a dashed zero line outside the measured range")
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: large positive/negative, mixed and all-zero power scale and fill")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="power-chart-scale-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
