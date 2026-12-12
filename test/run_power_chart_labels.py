#!/usr/bin/env python3
import json
import pathlib
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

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


def chart_state(tab):
    return tab.locator("#chart").evaluate("""canvas => ({
      width: canvas.width, cssWidth: canvas.clientWidth, image: canvas.toDataURL(),
      cache: lastChart, lastSuccess: lastDataUpdate.getTime(),
      warning: !document.getElementById('dataWarning').hidden,
      detail: document.getElementById('dataWarningDetail').textContent,
      mode: chartMode,
    })""")


def resize_failures(browser, html, clock):
    url = "http://topband.test"
    wide, narrow = {"width": 1100, "height": 900}, VIEWPORTS[0][1]
    tab = browser.new_page(viewport=wide, timezone_id="UTC")
    failures, errors = [], []
    polls = 0
    data = {**clock, "days_in": [2.5, 1.5, 3.0, 2.0, 1.0, 1.5, 2.0],
            "days_out": [1.5, 2.0, 1.0, 2.5, 1.5, 1.0, 2.5]}

    def send_data(route):
        nonlocal polls
        polls += 1
        if polls == 1:
            route.fulfill(json=data)
        else:
            route.fulfill(status=503)

    try:
        tab.on("pageerror", lambda error: errors.append(str(error)))
        tab.route(f"{url}/", lambda route: route.fulfill(content_type="text/html", body=html))
        tab.route(f"{url}/data", send_data)
        tab.clock.install(time=0)
        tab.clock.pause_at(1000)
        tab.goto(url)
        tab.clock.run_for(2000)
        expect(tab.locator("#t-soc")).to_have_text("80.0%")
        live = chart_state(tab)
        tab.clock.run_for(2000)
        tab.locator("#dataWarning").wait_for(state="visible")
        outage = chart_state(tab)
        if (polls != 2 or outage["lastSuccess"] != live["lastSuccess"]
                or outage["image"] != live["image"] or not outage["detail"]):
            failures.append("chart resize: expected the last successful draw and timestamp after the failed poll")

        for mode in ("power", "energy"):
            if mode == "energy":
                with tab.expect_response(f"{url}/data") as response:
                    tab.get_by_role("button", name="48h / 7D").evaluate("button => button.click()")
                if response.value.status != 503:
                    failures.append("chart resize: expected a failed request when switching to energy mode")
            start = chart_state(tab)
            if start["mode"] != mode or start["width"] != start["cssWidth"]:
                failures.append(f"{mode} resize: expected an active chart already drawn at the wide layout width")
            for name, viewport in (("narrow", narrow), ("wide", wide)):
                before = polls
                tab.set_viewport_size(viewport)
                # Let the browser deliver layout notifications without advancing the regular poll.
                tab.locator("#chart").evaluate("""canvas => new Promise(resolve => {
                  const observer = new ResizeObserver(() => { observer.disconnect(); resolve(); });
                  observer.observe(canvas);
                })""")
                tab.clock.run_for(250)
                state = chart_state(tab)
                if state["width"] != state["cssWidth"]:
                    failures.append(f"{mode} resize to {name}: bitmap {state['width']} px != CSS {state['cssWidth']} px")
                if ((name == "wide") != (state["image"] == start["image"])):
                    failures.append(f"{mode} resize to {name}: expected the cached plot rendered at the new width")
                if (state["cache"] != live["cache"] or state["lastSuccess"] != live["lastSuccess"]
                        or not state["warning"] or state["detail"] != outage["detail"]):
                    failures.append(f"{mode} resize to {name}: cached values or stale warning changed")
                if polls != before:
                    failures.append(f"{mode} resize to {name}: resize triggered a /data request")
    finally:
        tab.close()
    return failures + [f"chart resize script error: {error}" for error in errors]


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
    failures.extend(resize_failures(browser, html, clock))
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: no overlapping time labels; " + ", ".join(summary))
    print(f"PASS {source.name}: cached 48h and 7D charts resize during HTTP 503 without changing data, stale warning or request count")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="power-chart-labels-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        sys.exit(not all([check(browser, source, pathlib.Path(directory)) for source in sources]))
