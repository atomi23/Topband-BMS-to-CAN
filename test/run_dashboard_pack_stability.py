#!/usr/bin/env python3
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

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


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-pack-stability-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
