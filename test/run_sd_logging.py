#!/usr/bin/env python3
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

from run_dashboard_offline import chrome, dashboard_html, firmware_data, root


PROBE = """<script>
const payloads = %s;
let payload = payloads[0];
let dataUnavailable = false;
const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
window.fetch = async url => {
  if (url === '/data' && dataUnavailable) return new Response(null, {status: 503});
  return {ok: true, json: async () => url === '/data' ? payload : []};
};
addEventListener('DOMContentLoaded', () => {
  document.getElementById('l-set').parentElement.open = true;
  document.getElementById('l-logging').scrollIntoView({block: 'center'});
});
</script>"""

CHECK = """<script>
const snapshots = [];
const outages = {};
const sd = document.getElementById('i_sd');
const spy = document.getElementById('i_spy');
const status = document.getElementById('sd_stat');
const error = document.getElementById('sysErr');
const banner = () => error.style.display === 'none' ? '' : error.innerText;
const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));
const check = async i => {
  snapshots.push({
    enabled: [!sd.disabled, !spy.disabled],
    checked: [sd.checked, spy.checked],
    status: status.innerText,
    error: banner(),
  });
  if (i === 0) {
    sd.click();
    spy.click();
    const form = new FormData(sd.form);
    snapshots[0].submitted = [form.has(sd.name), form.has(spy.name)];
  }
  if ([2, 3, 4].includes(i)) {
    dataUnavailable = true;
    update();
    await nextTask();
    const language = document.getElementById('btnLang');
    language.click();
    outages[i] = {
      stale: document.body.hasAttribute('data-stale'),
      status: status.innerText,
      error: banner(),
    };
    dataUnavailable = false;
    payload = payloads[3];
    update();
    await nextTask();
    outages[i].recovery = {
      stale: document.body.hasAttribute('data-stale'),
      status: status.innerText,
      error: banner(),
    };
    language.click();
  }
  if (i + 1 < payloads.length) {
    payload = payloads[i + 1];
    initDone = false;
    update();
    setTimeout(() => check(i + 1), 50);
  } else {
    document.body.dataset.probe = JSON.stringify({snapshots, outages, errors});
  }
};
setTimeout(() => check(0), 2500);
</script>"""


def check(source, build):
    text = source.read_text()
    *lines, mounts = firmware_data(text, build, sd_cases=True).splitlines()
    payloads = [json.loads(line) for line in lines]
    supported = bool(re.search(r"^#define BOARD_LILYGO\b", text, re.M))
    page = build / "settings.html"
    dashboard = dashboard_html(text)
    probe = PROBE % json.dumps(payloads)
    command = [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--window-size=1000,760",
               f"--user-data-dir={build / 'chrome'}", "--virtual-time-budget=3500"]
    page.write_text(dashboard.replace("<head>", "<head>" + probe, 1).replace("</body>", CHECK + "</body>"))
    dom = subprocess.check_output([*command, "--dump-dom", page.as_uri()], text=True, stderr=subprocess.DEVNULL)
    result = json.loads(html.unescape(re.search(r'data-probe="([^"]*)"', dom).group(1)))
    failures = result["errors"]
    if len(result["snapshots"]) != len(payloads):
        failures.append(f"expected {len(payloads)} browser snapshots, got {len(result['snapshots'])}")
    if mounts != ("3" if supported else "0"):
        failures.append(f"expected {'3' if supported else '0'} mount attempts, got {mounts}")
    states = [
        ("defaults", [False, False], "AUS", ""),
        ("Raw Spy only", [False, True], "OK", ""),
        ("mount failure", [True, False], "KEINE KARTE", "KEINE KARTE"),
        ("complete write", [True, False], "OK", ""),
        ("short write", [True, False], "SD SCHREIBFEHLER", "SD SCHREIBFEHLER"),
        ("file open failure", [True, False], "SD SCHREIBFEHLER", "SD SCHREIBFEHLER"),
    ]
    for (name, checked, expected_status, expected_error), snapshot in zip(states, result["snapshots"]):
        want = {
            "enabled": [supported, supported],
            "checked": checked if supported else [False, False],
            "status": "Status: " + (expected_status if supported else "NICHT UNTERSTUETZT"),
            "error": expected_error if supported else "",
        }
        if name == "defaults":
            want["submitted"] = [supported, supported]
        for key, expected in want.items():
            if snapshot[key] != expected:
                failures.append(f"{name} {key}: expected {expected!r}, got {snapshot[key]!r}")
    for i, english_error in [(2, "NO CARD"), (3, ""), (4, "SD WRITE ERROR")]:
        expected = {
            "stale": True,
            "status": "Status: " + ((english_error or "OK") if supported else "NOT SUPPORTED"),
            "error": english_error if supported else "",
            "recovery": {"stale": False, "status": "Status: " + ("OK" if supported else "NOT SUPPORTED"),
                         "error": ""},
        }
        outage = result["outages"].get(str(i), {})
        for key, value in expected.items():
            if outage.get(key) != value:
                failures.append(f"{states[i][0]} language switch {key}: expected {value!r}, got {outage.get(key)!r}")
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: SD support, default form submission, Raw Spy mount, mount/write status, stale language switch and recovery")
    return True


if __name__ == "__main__":
    sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_06_*.ino"))
    with tempfile.TemporaryDirectory(prefix="sd-logging-") as directory:
        raise SystemExit(not all([check(source, pathlib.Path(directory)) for source in sources]))
