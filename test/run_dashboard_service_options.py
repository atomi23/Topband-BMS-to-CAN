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
(() => {
  const data = %s;
  const packs = Array.from({length: 16}, (_, id) => ({...data.bms[id % 2], id}));
  const counts = [16, 16, 16, 8, 16];
  const samples = [];
  const errors = [];
  addEventListener('error', e => errors.push(String(e.message)));
  addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
  let requests = 0;
  let observer;
  let added = 0, removed = 0, attributes = 0;

  function snapshot(select, count) {
    return {
      added, removed, attributes, count: select.options.length, selected: select.value,
      optionsMatch: select.options.length === count && [...select.options].every(
        (option, id) => option.value === String(id) && option.textContent === 'BMS ' + id),
    };
  }

  function capture(poll, count) {
    const select = document.getElementById('svc_bms');
    samples.push(snapshot(select, count));
    added = removed = attributes = 0;
    if (poll === 0) {
      select.value = '12';
      observer = new MutationObserver(records => {
        for (const record of records) {
          added += record.addedNodes.length;
          removed += record.removedNodes.length;
          attributes += Number(record.type === 'attributes');
        }
      });
      observer.observe(select, {childList: true, attributes: true, subtree: true});
    } else if (poll === 3) {
      select.value = '5';
    } else if (poll === 4) {
      observer.disconnect();
      showSetupWizardDialog();
      document.getElementById('wiz_cnt').value = '6';
      document.getElementById('wiz_apply').click();
      document.body.dataset.probe = JSON.stringify({samples, wizard: snapshot(select, 6), errors});
    }
  }

  window.fetch = url => Promise.resolve({
    ok: true,
    json: () => {
      if (String(url) !== '/data') return Promise.resolve({});
      const poll = requests++;
      const count = counts[poll];
      if (count !== undefined) setTimeout(() => capture(poll, count), 0);
      return Promise.resolve(structuredClone({
        ...data, config: {...data.config, cnt: count, setup_done: true}, bms: packs.slice(0, count),
      }));
    },
    text: () => Promise.resolve(''),
  });
})();
</script>"""


def check(source, build):
    text = source.read_text()
    page = build / f"{source.stem}.html"
    probe = PROBE.replace("%s", firmware_data(text, build))
    page.write_text(dashboard_html(text).replace("<head>", "<head>" + probe, 1))
    dom = subprocess.check_output([chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                                   f"--user-data-dir={build / 'chrome'}", "--virtual-time-budget=11000",
                                   "--dump-dom", page.as_uri()], text=True, stderr=subprocess.DEVNULL)
    match = re.search(r'data-probe="([^"]*)"', dom)
    if not match:
        print(f"FAIL {source.name}: did not capture five dashboard polls and the wizard")
        return False
    result = json.loads(html.unescape(match.group(1)))
    initial, same1, same2, shrink, grow = result["samples"]
    states = [initial, same1, same2, shrink, grow, result["wizard"]]
    passed = (not result["errors"]
              and all(state["optionsMatch"] for state in states)
              and [state["selected"] for state in states] == ["0", "12", "12", "0", "5", "5"]
              and all(state["added"] == state["removed"] == state["attributes"] == 0
                      for state in (same1, same2)))
    print(f"{'PASS' if passed else 'FAIL'} {source.name}: {json.dumps(result)}")
    return passed


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-service-options-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
