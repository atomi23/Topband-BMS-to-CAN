#!/usr/bin/env python3
import json
import pathlib
import subprocess
import sys
import tempfile

from run_dashboard_offline import browser_probe, dashboard_html, firmware_data, sources

# Records the power chart's clock labels (latest first) from one dashboard poll.
PROBE = """<script>
window.__errors = [];
addEventListener('error', e => __errors.push(String(e.message)));
addEventListener('unhandledrejection', e => __errors.push(String(e.reason)));
let __axis = [];
const __clearRect = CanvasRenderingContext2D.prototype.clearRect;
CanvasRenderingContext2D.prototype.clearRect = function () {
  if (this.canvas.id === 'chart') __axis = [];
  return __clearRect.apply(this, arguments);
};
const __fillText = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function (label) {
  if (this.canvas.id === 'chart' && this.textBaseline === 'top') __axis.push(label);
  return __fillText.apply(this, arguments);
};
const __data = %s;
window.fetch = url => Promise.resolve({
  ok: true,
  status: 200,
  json: () => Promise.resolve(String(url).startsWith('/data') ? structuredClone(__data) : {}),
  text: () => Promise.resolve(''),
});
setTimeout(() => document.body.setAttribute('data-probe', JSON.stringify({axis: __axis, errors: __errors})), 2500);
</script>"""

# Seconds after the last sample at 10:00:00 UTC and the latest label each poll must show.
POLLS = [("+5 s", "10:00"), ("+65 s", "10:00"), ("+175 s", "10:00"), ("new sample +5 s", "10:03")]


def check(source, build):
    text = source.read_text()
    html = dashboard_html(text)
    firmware_data(text, build)
    responses = subprocess.check_output([str(build / "dashboard_data"), "clock"], text=True).splitlines()
    failures = []
    axes = []
    for (poll, expected), data in zip(POLLS, responses):
        probe = browser_probe(build / f"{source.stem}.html", html, data, PROBE)
        failures.extend(f"{poll}: script error: {error}" for error in probe["errors"])
        axis = probe["axis"]
        axes.append(axis)
        if not axis or axis[0] != expected:
            failures.append(f"poll {poll}: latest label {axis[:1]} instead of ['{expected}'], ts={json.loads(data)['ts']}")
    if axes[1:3] != axes[:1] * 2:
        failures.append(f"axis moved between polls without a new sample: {[a[:3] for a in axes[:3]]}")
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: axis stays at the 10:00 sample over polls at +5/+65/+175 s, advances to 10:03 with the next sample")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="power-chart-axis-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
