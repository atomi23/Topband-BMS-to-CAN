#!/usr/bin/env python3
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, sources

PROBE = """<script>
const initial = %s;
initial.bms.push({...initial.bms[1], id: 2});
initial.config.cnt = initial.bms.length;
const changed = structuredClone(initial);
changed.bms[1].soc = 81;
changed.bms[1].cells[0] = 3.125;

const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
let polls = 0;
let before;
let identical;
const same = (a, b) => a.length === b.length && a.every((node, i) => node === b[i]);
function snapshot() {
  const nodes = selector => [...document.querySelectorAll('#bmsCon ' + selector)];
  return {
    cards: nodes('[id^="bms-"].card'),
    headers: nodes('[id^="bms-h-"] *'),
    details: nodes('details'),
    summaries: nodes('summary'),
    values: nodes('.c-box'),
    offline: document.querySelector('#bms-0 .pill')?.textContent === 'OFF' &&
             !document.querySelector('#bms-0 .b-det'),
  };
}
function capture(poll) {
  const current = snapshot();
  if (poll === 1) {
    before = current;
    const summary = current.summaries[0];
    if (summary) {
      summary.parentElement.open = true;
      summary.focus();
    }
    current.focused = !!summary && document.activeElement === summary;
  } else if (poll === 2) {
    identical = {
      cards: same(before.cards, current.cards),
      headers: same(before.headers, current.headers),
      details: same(before.details, current.details) && same(before.summaries, current.summaries),
      replaced: before.values.filter((node, i) => node !== current.values[i]).length,
      focus: document.activeElement.tagName,
      focused: document.activeElement === before.summaries[0],
      open: current.details[0]?.open ?? false,
      offline: current.offline,
    };
  } else if (poll === 3) {
    document.body.dataset.probe = JSON.stringify({
      ready: before.cards.length === 3 && before.details.length === 2 &&
             before.values.length === initial.bms[1].cells.length * 2 +
                                      initial.bms[1].temps.length * 2 && before.focused,
      identical,
      changed: document.querySelector('#bms-h-1')?.textContent.includes('81%%') &&
               document.querySelector('#bms-1 details .c-box')?.textContent === '3.125',
      changedOpen: current.details[0]?.open ?? false,
      offline: before.offline && current.offline,
      errors,
    });
  }
}
window.fetch = url => Promise.resolve({
  ok: true,
  json: () => {
    if (String(url) !== '/data') return Promise.resolve({});
    const poll = ++polls;
    setTimeout(() => capture(poll), 0);
    return Promise.resolve(structuredClone(poll <= 2 ? initial : changed));
  },
  text: () => Promise.resolve(''),
});
</script>"""


def check(source, build):
    text = source.read_text()
    page = build / f"{source.stem}.html"
    page.write_text(dashboard_html(text).replace("<head>", "<head>" + PROBE % firmware_data(text, build), 1))
    dom = subprocess.check_output([chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                                   f"--user-data-dir={build / 'chrome'}", "--virtual-time-budget=7000",
                                   "--dump-dom", page.as_uri()], text=True, stderr=subprocess.DEVNULL)
    match = re.search(r'data-probe="([^"]*)"', dom)
    if not match:
        print(f"FAIL {source.name}: did not capture three dashboard polls")
        return False
    result = json.loads(html.unescape(match.group(1)))
    identical = result["identical"]
    passed = (result["ready"] and not result["errors"] and result["changed"] and result["changedOpen"]
              and result["offline"] and identical["offline"] and identical["cards"] and identical["headers"]
              and identical["details"] and identical["replaced"] == 0 and identical["focused"] and identical["open"])
    print(f"{'PASS' if passed else 'FAIL'} {source.name}: {json.dumps(result)}")
    return passed


def check_list_keyboard(source, build, browser):
    text = source.read_text()
    readings = json.loads(firmware_data(text, build))
    url = "http://dashboard.test"
    status = 200
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""const realInterval = window.setInterval;
        window.setInterval = (fn, ...args) => fn.name === 'update' ? 0 : realInterval(fn, ...args);""")
    dashboard = dashboard_html(text)

    def respond(route):
        if route.request.url == url + "/data":
            route.fulfill(json=readings, status=status)
        elif route.request.url == url + "/":
            route.fulfill(body=dashboard, content_type="text/html")
        else:
            route.fulfill(body="")

    page.route(url + "/**", respond)

    def refresh(action):
        with page.expect_response(url + "/data"):
            action()
        page.wait_for_function("!dataRequestPending")

    try:
        page.goto(url)
        refresh(page.locator("#btnView").click)
        row = page.locator("#bms-1")
        header = row.locator(".list-head-grid")
        panel = row.locator(".b-det")
        cells = panel.locator("summary")
        expect(header).to_contain_text("80%")
        expect(panel).to_be_hidden()
        page.locator("#sysCard button").focus()
        page.keyboard.press("Tab")
        focused = page.locator(":focus").evaluate("(el) => el.outerHTML.split('>')[0] + '>'")
        assert header.evaluate("(el) => el === document.activeElement"), (
            f"Tab from the chart button skipped the online List header; focus landed on {focused}")
        expect(header).to_have_attribute("type", "button")
        assert header.get_attribute("aria-controls") == panel.get_attribute("id") not in ("", None)
        expect(page.locator("#bms-0 button, #bms-0 .b-det")).to_have_count(0)

        def expanded(opened):
            expect(header).to_have_attribute("aria-expanded", str(opened).lower())
            if opened:
                expect(panel).to_be_visible()
            else:
                expect(panel).to_be_hidden()

        expanded(False)
        for key in ("Enter", "Space"):
            page.keyboard.press(key)
            expanded(True)
            page.keyboard.press(key)
            expanded(False)

        header.click()
        expanded(True)
        header.click()
        expanded(False)
        page.keyboard.press("Enter")
        expanded(True)
        nodes = page.evaluate_handle("() => Array.from(document.querySelectorAll("
                                     "'#bms-1 .list-head-grid, #bms-1 .b-det, #bms-1 summary'))")

        def stable_refresh(focus):
            refresh(lambda: page.evaluate("update()"))
            assert nodes.evaluate("""nodes => nodes.every((node, i) => node ===
                document.querySelectorAll('#bms-1 .list-head-grid, #bms-1 .b-det, #bms-1 summary')[i])""")
            expect(focus).to_be_focused()
            expanded(True)

        stable_refresh(header)
        readings["bms"][1]["soc"] = 81
        stable_refresh(header)
        expect(header).to_contain_text("81%")

        page.keyboard.press("Tab")
        expect(cells).to_be_focused()
        page.keyboard.press("Enter")
        expect(panel.locator("details[open]")).to_have_count(1)
        readings["bms"][1]["cells"][0] = 3.125
        stable_refresh(cells)
        expect(panel.locator("details[open] .c-box").first).to_have_text("3.125")
        soc = header.get_by_text("81%", exact=True)
        for current, color in [(0.6, "rgb(16, 185, 129)"), (-0.6, "rgb(245, 158, 11)"),
                               (0, None), (0.1, None), (-0.1, None), (0.5, None), (-0.5, None)]:
            readings["bms"][1]["current"] = current
            stable_refresh(cells)
            expected = color or header.evaluate("el => getComputedStyle(el).color")
            expect(soc).to_have_css("color", expected)
        status = 503
        stable_refresh(cells)
        expect(page.locator("#dataWarning")).to_be_visible()
        page.keyboard.press("Space")
        expect(panel.locator("details[open]")).to_have_count(0)
        assert not errors, errors
    except AssertionError as error:
        print(f"FAIL {source.name} List keyboard disclosure: {error}")
        return False
    finally:
        page.close()
    print(f"PASS {source.name} List keyboard disclosure")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-pack-stability-") as directory, sync_playwright() as playwright:
        build = pathlib.Path(directory)
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        sys.exit(not all([result for source in sources
                          for result in (check(source, build), check_list_keyboard(source, build, browser))]))
