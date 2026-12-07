#!/usr/bin/env python3
import json
import pathlib
import re
import sys
import tempfile

from run_dashboard_offline import browser_probe, firmware_data, sources

PROBE = """<script>
const base = %s;
base.config.theme = 6;
base.ts = base.hist_ts = Date.UTC(2026, 11, 7, 10, 0) / 1000;
base.days_in = [4.2, 3.8, 5.1, 2.9, 4.5, 3.3, 4.0];
base.days_out = [3.1, 4.0, 2.7, 3.6, 3.9, 2.8, 3.4];

const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));

let connectedChartDraws = 0;
const origStroke = CanvasRenderingContext2D.prototype.stroke;
CanvasRenderingContext2D.prototype.stroke = function () {
  if (this.canvas.id === 'chart' && this.canvas.isConnected && this.strokeStyle instanceof CanvasGradient) {
    connectedChartDraws++;
  }
  return origStroke.apply(this, arguments);
};
const origFillRect = CanvasRenderingContext2D.prototype.fillRect;
let connectedBarDraws = 0;
CanvasRenderingContext2D.prototype.fillRect = function (x, y, w, h) {
  if (this.canvas.id === 'chart' && this.canvas.isConnected && w > 5 && h > 5) {
    connectedBarDraws++;
  }
  return origFillRect.apply(this, arguments);
};

function nonTransparentPixels(canvas) {
  if (!canvas || !canvas.width || !canvas.height) return 0;
  const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
  let count = 0;
  for (let i = 3; i < data.length; i += 4) {
    if (data[i] > 0) count++;
  }
  return count;
}

function dragSwap(src, tgt) {
  const dt = new DataTransfer();
  src.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt }));
  tgt.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt }));
  tgt.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
  src.dispatchEvent(new DragEvent('dragend', { bubbles: true, cancelable: true, dataTransfer: dt }));
}

let polls = 0;
let beforeDrag = null;
let afterDrop = null;
let afterNextPoll = null;
let afterBarPoll = null;
let canvasRef = null;
let sysRef = null;
let bms0Ref = null;

function handlePoll(poll) {
  const sys = document.getElementById('sysCard');
  const bms0 = document.getElementById('bms-0');
  const chart = document.getElementById('chart');
  if (poll === 2) {
    canvasRef = chart;
    sysRef = sys;
    bms0Ref = bms0;
    const sysRect = sys.getBoundingClientRect();
    const bms0Rect = bms0.getBoundingClientRect();
    beforeDrag = {
      customTheme: document.body.classList.contains('theme-custom'),
      sysDraggable: sys.getAttribute('draggable') === 'true',
      bms0Draggable: bms0.getAttribute('draggable') === 'true',
      sysAboveBms0: sysRect.top < bms0Rect.top,
      pixels: nonTransparentPixels(chart),
    };
    toggleEdit();
    dragSwap(sys, bms0);
    // Drop with no active drag source must not throw.
    bms0.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: new DataTransfer() }));
    const sysAfter = document.getElementById('sysCard');
    const bms0After = document.getElementById('bms-0');
    const chartAfter = document.getElementById('chart');
    const sysRectAfter = sysAfter.getBoundingClientRect();
    const bms0RectAfter = bms0After.getBoundingClientRect();
    afterDrop = {
      bms0AboveSys: bms0RectAfter.top < sysRectAfter.top,
      sameSysNode: sysAfter === sysRef,
      sameBms0Node: bms0After === bms0Ref,
      sameCanvasNode: chartAfter === canvasRef && canvasRef.isConnected,
      sysParentId: sysAfter.parentElement?.id || null,
      bms0ParentId: bms0After.parentElement?.id || null,
      pixels: nonTransparentPixels(chartAfter),
    };
    connectedChartDraws = 0;
  } else if (poll === 3) {
    const chartAfter = document.getElementById('chart');
    afterNextPoll = {
      sameCanvasNode: chartAfter === canvasRef && canvasRef.isConnected,
      connectedChartDraws,
      pixels: nonTransparentPixels(chartAfter),
      power: document.getElementById('t-pwr')?.textContent || '',
    };
    connectedBarDraws = 0;
    toggleChartMode();
  } else if (poll === 4) {
    const chartAfter = document.getElementById('chart');
    afterBarPoll = {
      sameCanvasNode: chartAfter === canvasRef && canvasRef.isConnected,
      connectedBarDraws,
      pixels: nonTransparentPixels(chartAfter),
    };
    toggleView();
    const listOrderOk = document.getElementById('bms-0').getBoundingClientRect().top <
                        document.getElementById('sysCard').getBoundingClientRect().top &&
                        document.getElementById('sysCard').getBoundingClientRect().top <
                        document.getElementById('bms-1').getBoundingClientRect().top;
    toggleView();
    const gridOrderOk = document.getElementById('bms-0').getBoundingClientRect().top <
                        document.getElementById('sysCard').getBoundingClientRect().top &&
                        document.getElementById('sysCard').getBoundingClientRect().top <
                        document.getElementById('bms-1').getBoundingClientRect().top;
    document.body.setAttribute('data-probe', JSON.stringify({
      beforeDrag,
      afterDrop,
      afterNextPoll,
      afterBarPoll,
      afterToggleView: { listOrderOk, gridOrderOk },
      errors,
    }));
  }
}

window.fetch = url => Promise.resolve({
  ok: true,
  status: 200,
  json: () => {
    if (String(url) !== '/data') return Promise.resolve({});
    const poll = ++polls;
    const payload = structuredClone(base);
    if (poll >= 3) {
      payload.victron.total_power = 2150;
      payload.history[payload.history.length - 1] = 2150;
    }
    setTimeout(() => handlePoll(poll), 0);
    return Promise.resolve(payload);
  },
  text: () => Promise.resolve(''),
});
</script>"""


def custom_theme_html(text):
    root_handler = re.search(
        r'^void handleRoot\(\) \{.*?server\.send\(200, "text/html", h\);',
        text,
        re.M | re.S,
    ).group()
    theme6 = re.search(r'else if\(g_theme_id == 6\) cv="([^"]*)";', root_handler).group(1)
    html = theme6.join(re.findall(r'R"rawliteral\((.*?)\)rawliteral"', root_handler, re.S))
    return html.replace("%FW_TITLE%", "Topband")


def check(source, build):
    text = source.read_text()
    html = custom_theme_html(text)
    data = firmware_data(text, build)
    probe = browser_probe(build / f"{source.stem}.html", html, data, PROBE, budget=10000)
    failures = [f"script error: {err}" for err in probe["errors"]]

    before = probe["beforeDrag"]
    if not (before["customTheme"] and before["sysDraggable"] and before["bms0Draggable"]
            and before["sysAboveBms0"] and before["pixels"] > 0):
        failures.append(f"before drag: unexpected baseline {before}")

    drop = probe["afterDrop"]
    if not drop["bms0AboveSys"]:
        failures.append(f"after drop: expected BMS #0 above System card, got {drop}")
    if not (drop["sameSysNode"] and drop["sameBms0Node"]):
        failures.append(f"after drop: card node identity lost: {drop}")
    if drop["sysParentId"] != "mainGrid" or drop["bms0ParentId"] != "bmsCon":
        failures.append(f"after drop: container ownership broken: {drop}")
    if not drop["sameCanvasNode"]:
        failures.append(f"after drop: chart canvas detached or replaced: {drop}")
    if drop["pixels"] == 0:
        failures.append(f"after drop: visible chart canvas is blank: {drop}")

    next_poll = probe["afterNextPoll"]
    if not (next_poll["sameCanvasNode"] and next_poll["connectedChartDraws"] > 0
            and next_poll["pixels"] > 0 and next_poll["power"] == "2150 W"):
        failures.append(f"next poll after drag: chart did not redraw on live canvas: {next_poll}")

    bar_poll = probe["afterBarPoll"]
    if not (bar_poll["sameCanvasNode"] and bar_poll["connectedBarDraws"] > 0 and bar_poll["pixels"] > 0):
        failures.append(f"7D bar chart after drag: did not redraw on live canvas: {bar_poll}")

    toggle = probe["afterToggleView"]
    if not (toggle["listOrderOk"] and toggle["gridOrderOk"]):
        failures.append(f"view toggle after drag: card order lost: {toggle}")

    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: Custom drag reorders cards, keeps live canvas/containers, redraws 48h and 7D charts")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="custom-drag-chart-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
