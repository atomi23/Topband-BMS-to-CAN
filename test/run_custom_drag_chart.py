#!/usr/bin/env python3
import json
import pathlib
import re
import sys
import tempfile

from playwright.sync_api import sync_playwright

from run_dashboard_offline import chrome, firmware_data, sources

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

function systemAbovePack() {
  return document.getElementById('sysCard').getBoundingClientRect().top <
         document.getElementById('bms-0').getBoundingClientRect().top;
}

function editState() {
  return {
    active: document.body.classList.contains('edit-active'),
    sysDraggable: document.getElementById('sysCard').draggable,
    bms0Draggable: document.getElementById('bms-0').draggable,
    visibleHandles: [...document.querySelectorAll('.drag-handle')].filter(el => el.offsetHeight > 0).length,
  };
}

let polls = 0;
let beforeDrag = null;
let afterDrop = null;
let afterNextPoll = null;
let afterBarPoll = null;
let canvasRef = null;
let sysRef = null;
let bms0Ref = null;

function captureBeforeDrag() {
  const sys = document.getElementById('sysCard');
  const bms0 = document.getElementById('bms-0');
  const chart = document.getElementById('chart');
  canvasRef = chart;
  sysRef = sys;
  bms0Ref = bms0;
  beforeDrag = {
    ...editState(),
    customTheme: document.body.classList.contains('theme-custom'),
    sysAboveBms0: systemAbovePack(),
    pixels: nonTransparentPixels(chart),
  };
}

function captureAfterDrop() {
  const bms0 = document.getElementById('bms-0');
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
}

function handlePoll(poll) {
  if (poll === 3) {
    const chartAfter = document.getElementById('chart');
    afterNextPoll = {
      ...editState(),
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


def drag(tab, source, target):
    card = tab.locator(source)
    handle = card.locator(".drag-handle")
    start = (handle if handle.is_visible() else card).bounding_box()
    end = tab.locator(target).bounding_box()
    tab.mouse.move(start["x"] + start["width"] / 2, start["y"] + 8)
    tab.mouse.down()
    tab.mouse.move(end["x"] + end["width"] / 2, end["y"] + 12, steps=12)
    tab.mouse.move(end["x"] + end["width"] / 2, end["y"] + 16)
    tab.mouse.up()


def render(browser, page, html, data):
    page.write_text(html.replace("<head>", "<head>" + PROBE % data, 1))
    tab = browser.new_page(viewport={"width": 1440, "height": 1000}, timezone_id="UTC")
    tab.clock.install(time=0)
    tab.clock.pause_at(1000)
    tab.goto(page.as_uri())
    tab.clock.run_for(4100)
    return tab


def check(browser, source, build):
    text = source.read_text()
    html = custom_theme_html(text)
    data = firmware_data(text, build)
    tab = render(browser, build / f"{source.stem}.html", html, data)
    tab.evaluate("captureBeforeDrag()")
    drag(tab, "#sysCard", "#bms-0")
    off_drag_unchanged = tab.evaluate("systemAbovePack()")
    tab.locator("#editBtn").click()
    if not off_drag_unchanged:
        drag(tab, "#bms-0", "#sysCard")
    drag(tab, "#sysCard", "#bms-0")
    tab.evaluate("captureAfterDrop()")
    tab.clock.run_for(2000)
    tab.wait_for_function("afterNextPoll !== null", polling=0.05)
    tab.locator("#editBtn").click()
    after_exit = tab.evaluate("editState()")
    drag(tab, "#bms-0", "#sysCard")
    exit_drag_unchanged = not tab.evaluate("systemAbovePack()")
    if not exit_drag_unchanged:
        tab.locator("#editBtn").click()
        drag(tab, "#sysCard", "#bms-0")
        tab.locator("#editBtn").click()
    tab.clock.run_for(2000)
    tab.wait_for_selector("body[data-probe]", state="attached")
    probe = json.loads(tab.get_attribute("body", "data-probe"))
    tab.locator("#editBtn").click()
    tab.locator("#btnView").click()
    tab.wait_for_function("!dataRequestPending", polling=0.05)
    editing_before_theme_change = tab.evaluate("editMode && document.body.classList.contains('edit-active')")
    tab.locator("#i_theme").select_option("3", force=True)
    tab.clock.run_for(2000)
    tab.wait_for_function("!dataRequestPending", polling=0.05)
    changed_theme = tab.evaluate("""({
        editMode,
        liveTheme: document.body.classList.contains('theme-live'),
        edit: editState(),
    })""")
    details = tab.locator("#bms-1 .b-det")
    details_before_click = details.is_visible()
    tab.locator("#bms-1 .list-head-grid").click()
    details_after_click = details.is_visible()
    tab.close()
    failures = [f"script error: {err}" for err in probe["errors"]]

    before = probe["beforeDrag"]
    if not (before["customTheme"] and before["sysAboveBms0"] and before["pixels"] > 0):
        failures.append(f"before drag: unexpected baseline {before}")
    if any(before[key] for key in ("active", "sysDraggable", "bms0Draggable", "visibleHandles")):
        failures.append(f"before Edit: drag is not disabled: {before}")
    if not off_drag_unchanged:
        failures.append("before Edit: dragging changed the card order")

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
    if not all(next_poll[key] for key in ("active", "sysDraggable", "bms0Draggable", "visibleHandles")):
        failures.append(f"next poll after drag: Edit did not stay active: {next_poll}")
    if not (next_poll["sameCanvasNode"] and next_poll["connectedChartDraws"] > 0
            and next_poll["pixels"] > 0 and next_poll["power"] == "2150 W"):
        failures.append(f"next poll after drag: chart did not redraw on live canvas: {next_poll}")
    if any(after_exit.values()):
        failures.append(f"after Edit: drag is not disabled: {after_exit}")
    if not exit_drag_unchanged:
        failures.append("after Edit: dragging changed the card order")

    bar_poll = probe["afterBarPoll"]
    if not (bar_poll["sameCanvasNode"] and bar_poll["connectedBarDraws"] > 0 and bar_poll["pixels"] > 0):
        failures.append(f"7D bar chart after drag: did not redraw on live canvas: {bar_poll}")

    toggle = probe["afterToggleView"]
    if not (toggle["listOrderOk"] and toggle["gridOrderOk"]):
        failures.append(f"view toggle after drag: card order lost: {toggle}")

    if (not editing_before_theme_change or not changed_theme["liveTheme"]
            or changed_theme["editMode"] or any(changed_theme["edit"].values())):
        failures.append(f"theme changed away from Custom: expected Edit to end, got {changed_theme}")
    if details_before_click or not details_after_click:
        failures.append("theme changed away from Custom: list-view BMS details did not open on click")

    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: Custom drag requires Edit across polls, preserves card order and live 48h/7D charts, and exits Edit when leaving Custom")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="custom-drag-chart-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        sys.exit(not all([check(browser, source, pathlib.Path(directory)) for source in sources]))
