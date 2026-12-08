#!/usr/bin/env python3
import json
import pathlib
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, sources

# Records every power chart time label with its drawn extent from the last dashboard poll.
PROBE = """<script>
window.__errors = [];
addEventListener('error', e => __errors.push(String(e.message)));
addEventListener('unhandledrejection', e => __errors.push(String(e.reason)));
let __labels = [];
const __clearRect = CanvasRenderingContext2D.prototype.clearRect;
CanvasRenderingContext2D.prototype.clearRect = function () {
  if (this.canvas.id === 'chart') __labels = [];
  return __clearRect.apply(this, arguments);
};
const __fillText = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function (label, x) {
  if (this.canvas.id === 'chart' && this.textBaseline === 'top') {
    const width = this.measureText(label).width;
    const left = this.textAlign === 'right' ? x - width : x - width / 2;
    __labels.push({label, left, right: left + width});
  }
  return __fillText.apply(this, arguments);
};
const __data = %s;
window.fetch = url => Promise.resolve({
  ok: true,
  status: 200,
  json: () => Promise.resolve(String(url).startsWith('/data') ? structuredClone(__data) : {}),
  text: () => Promise.resolve(''),
});
setTimeout(() => document.body.setAttribute('data-probe', JSON.stringify({
  width: document.getElementById('chart').width, labels: __labels, errors: __errors})), 2500);
</script>"""

# 48 h ending at the 2026-11-29 10:03 UTC sample; both midnights lie inside the window.
# At 1052 px the canvas is 1000 px wide and the latest tick lands a rounding error past it.
VIEWPORTS = [("390 px phone", {"width": 390, "height": 844}), ("1052 px tablet", {"width": 1052, "height": 900}),
             ("1440 px desktop", {"width": 1440, "height": 900})]
CLOCK = {"latest": "10:03", "required": {"29.11.", "28.11."}}
RELATIVE = {"latest": "0 min", "required": set()}


def overlaps(labels):
    ordered = sorted(labels, key=lambda label: label["left"])
    return [f"{a['label']}|{b['label']}" for a, b in zip(ordered, ordered[1:]) if b["left"] < a["right"]]


def render(browser, page, html, data, viewport):
    page.write_text(html.replace("<head>", "<head>" + PROBE % data, 1))
    context = browser.new_context(viewport=viewport, timezone_id="UTC")
    tab = context.new_page()
    tab.goto(page.as_uri())
    tab.wait_for_selector("body[data-probe]", state="attached", timeout=10000)
    probe = json.loads(tab.get_attribute("body", "data-probe"))
    context.close()
    return probe


def check(browser, source, build):
    text = source.read_text()
    html = dashboard_html(text)
    firmware_data(text, build)
    clock = json.loads(subprocess.check_output([str(build / "dashboard_data"), "clock"], text=True).splitlines()[-1])
    relative = {**clock, "hist_ts": 0}
    failures, summary = [], []
    for name, viewport in VIEWPORTS:
        for mode, data, expected in [("synced", clock, CLOCK), ("unsynced", relative, RELATIVE)]:
            probe = render(browser, build / f"{source.stem}.html", html, json.dumps(data), viewport)
            case = f"{name} {mode}"
            failures.extend(f"{case}: script error: {error}" for error in probe["errors"])
            labels = probe["labels"]
            names = [label["label"] for label in labels]
            if not names or names[0] != expected["latest"]:
                failures.append(f"{case}: latest label {names[:1]} instead of {expected['latest']!r}")
            if not expected["required"].issubset(names):
                failures.append(f"{case}: midnight labels {sorted(expected['required'])} missing from {names}")
            if len(names) < 5:
                failures.append(f"{case}: only {len(names)} labels {names}")
            clashes = overlaps(labels)
            if clashes:
                failures.append(f"{case}: {len(clashes)} overlapping label pairs of {len(names)} ({', '.join(clashes[:3])}, ...)")
            outside = [label["label"] for label in labels if label["left"] < 0 or label["right"] > probe["width"] + 0.5]
            if outside:
                failures.append(f"{case}: labels outside the {probe['width']} px canvas: {outside}")
            summary.append(f"{case} {probe['width']} px: {len(names)} labels")
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: no overlapping time labels; " + ", ".join(summary))
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="power-chart-labels-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        sys.exit(not all([check(browser, source, pathlib.Path(directory)) for source in sources]))
