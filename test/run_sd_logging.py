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
const errors = [];
addEventListener('error', e => errors.push(String(e.message)));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
window.fetch = url => Promise.resolve({
  ok: true,
  json: () => Promise.resolve(url === '/data' ? payload : []),
});
addEventListener('DOMContentLoaded', () => {
  document.getElementById('l-set').parentElement.open = true;
  document.getElementById('l-logging').scrollIntoView({block: 'center'});
});
</script>"""

CHECK = """<script>
const snapshots = [];
const sd = document.getElementById('i_sd');
const spy = document.getElementById('i_spy');
const status = document.getElementById('sd_stat');
const error = document.getElementById('sysErr');
const check = i => {
  snapshots.push({
    enabled: [!sd.disabled, !spy.disabled],
    checked: [sd.checked, spy.checked],
    status: status.innerText,
    error: error.style.display === 'none' ? '' : error.innerText,
  });
  if (i === 0) {
    sd.click();
    spy.click();
    const form = new FormData(sd.form);
    snapshots[0].submitted = [form.has(sd.name), form.has(spy.name)];
  }
  if (i + 1 < payloads.length) {
    payload = payloads[i + 1];
    initDone = false;
    update();
    setTimeout(() => check(i + 1), 50);
  } else {
    document.body.dataset.probe = JSON.stringify({snapshots, errors});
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
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: SD support, default form submission, Raw Spy mount, mount/write status")
    return True


if __name__ == "__main__":
    sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_04_*.ino"))
    with tempfile.TemporaryDirectory(prefix="sd-logging-") as directory:
        raise SystemExit(not all([check(source, pathlib.Path(directory)) for source in sources]))
