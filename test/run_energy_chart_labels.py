#!/usr/bin/env python3
import itertools
import json
import math
import pathlib
import sys
import tempfile

from playwright.sync_api import sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, sources

VIEWPORTS = (390, 1100)
ENERGY_IN, ENERGY_OUT = 12.3, 12.4

PROBE = """
window.energyChart = {labels: [], bars: []};
const clearRect = CanvasRenderingContext2D.prototype.clearRect;
CanvasRenderingContext2D.prototype.clearRect = function () {
  if (this.canvas.id === 'chart') window.energyChart = {labels: [], bars: []};
  return clearRect.apply(this, arguments);
};
const fillText = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function (label, x, y) {
  if (this.canvas.id === 'chart' && this.textAlign === 'center' && /^\\d+\\.\\d$/.test(label)) {
    const m = this.measureText(label);
    energyChart.labels.push({label, x, y, left: x - m.actualBoundingBoxLeft,
      right: x + m.actualBoundingBoxRight, top: y - m.actualBoundingBoxAscent,
      bottom: y + m.actualBoundingBoxDescent});
  }
  return fillText.apply(this, arguments);
};
const fillRect = CanvasRenderingContext2D.prototype.fillRect;
CanvasRenderingContext2D.prototype.fillRect = function (x, y, width, height) {
  if (this.canvas.id === 'chart' && ['#10b981', '#f59e0b'].includes(this.fillStyle)) {
    energyChart.bars.push({x, y, width, height, color: this.fillStyle});
  }
  return fillRect.apply(this, arguments);
};
const data = %s;
window.fetch = async url => ({
  ok: true,
  json: async () => String(url).startsWith('/data') ? structuredClone(data) : {},
  text: async () => '',
});
"""


def energy_fixture(text, build):
    data = json.loads(firmware_data(text, build).splitlines()[-1])
    return {**data, "days_in": [ENERGY_IN] * 7, "days_out": [ENERGY_OUT] * 7}


def open_energy_chart(page, html_file, data):
    page.add_init_script(PROBE % json.dumps(data))
    page.goto(html_file.as_uri())
    page.wait_for_function("!document.getElementById('t-soc').textContent.startsWith('--')")
    page.get_by_role("button", name="48h / 7D").click()
    return page.evaluate("""() => {
      const canvas = document.getElementById('chart');
      return {...energyChart, width: canvas.width, height: canvas.height};
    }""")


def check(browser, source, build):
    text = source.read_text()
    html_file = build / f"{source.stem}.html"
    html_file.write_text(dashboard_html(text))
    data = energy_fixture(text, build)
    passed = True
    for width in VIEWPORTS:
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        probe = open_energy_chart(page, html_file, data)
        page.close()
        labels = sorted(probe["labels"], key=lambda label: label["x"])
        bars = sorted(probe["bars"], key=lambda bar: bar["x"])
        if [label["label"] for label in labels] != ["12.3", "12.4"] * 7:
            errors.append(f"expected seven 12.3 / 12.4 label pairs, got {[label['label'] for label in labels]}")
        if [bar["color"] for bar in bars] != ["#10b981", "#f59e0b"] * 7:
            errors.append(f"expected seven green / orange bar pairs, got {len(bars)} bars")
        for x, (label, bar) in enumerate(zip(labels, bars)):
            value = (ENERGY_IN, ENERGY_OUT)[x % 2]
            expected_height = 160 * value / (1.1 * ENERGY_OUT)
            if not (math.isclose(bar["height"], expected_height)
                    and math.isclose(label["x"], bar["x"] + bar["width"] / 2)):
                errors.append(f"bar {x + 1}: incorrect height or label centering")
            if width == 1100 and not math.isclose(label["y"], bar["y"] - 2):
                errors.append(f"bar {x + 1}: desktop label moved vertically")
        clashes = sum(
            a["left"] < b["right"] and b["left"] < a["right"]
            and a["top"] < b["bottom"] and b["top"] < a["bottom"]
            for a, b in itertools.combinations(labels, 2)
        )
        if clashes:
            errors.append(f"{clashes} overlapping label pairs")
        if any(label["left"] < 0 or label["right"] > probe["width"]
               or label["top"] < 0 or label["bottom"] > probe["height"] for label in labels):
            errors.append("labels outside the canvas")
        case = f"{source.name} at {width} px ({probe['width']} px canvas)"
        if errors:
            print(f"FAIL {case}: {'; '.join(errors)}")
            passed = False
        else:
            print(f"PASS {case}: 7 bar pairs, 14 value labels, no overlaps")
    return passed


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="energy-chart-labels-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        sys.exit(not all([check(browser, source, pathlib.Path(directory)) for source in sources]))
