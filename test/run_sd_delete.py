#!/usr/bin/env python3
import json
import pathlib
import re
import subprocess
import sys
import tempfile

from run_dashboard_offline import browser_probe, dashboard_html, firmware_data, root, sources


PROBE = """<script>
const {readings, action} = %s;
Object.assign(readings, {sd_ok: true, sd_supported: true});
let listRequests = 0;
const deleteRequests = [];
window.confirm = () => true;
window.fetch = async url => {
  if (url === '/data') return {ok: true, json: async () => structuredClone(readings)};
  if (url === '/sd/list') {
    listRequests++;
    return {ok: true, json: async () => [{name: 'log.csv', size: 1024}]};
  }
  deleteRequests.push(url);
  return new Response('Delete failed', {status: 500});
};
const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));
addEventListener('unhandledrejection', event => {
  document.body.dataset.probe = JSON.stringify({scriptError: String(event.reason)});
});
addEventListener('DOMContentLoaded', async () => {
  const settings = document.getElementById('l-set').parentElement;
  if (performance.getEntriesByType('navigation')[0].type === 'reload') {
    document.body.dataset.probe = JSON.stringify({reloaded: true, settingsOpen: settings.open});
    return;
  }
  settings.open = true;
  update();
  await nextTask();
  const button = document.querySelector(action === 'bulk' ? '#btn-wipe' : '#fileTable tr button:last-child');
  button.click();
  await nextTask();
  update();
  await nextTask();
  const alert = document.querySelector('#sd_section [role="alert"]:not([hidden])');
  document.body.dataset.probe = JSON.stringify({
    settingsOpen: settings.open,
    listRequests,
    deleteRequests,
    error: alert?.innerText || '',
  });
});
</script>"""


def check_dashboard(source, text, build):
    html = dashboard_html(text)
    data = json.loads(firmware_data(text, build))
    failed = False
    for action, path in [("single", "file=/log.csv"), ("bulk", "all=1")]:
        result = browser_probe(build / f"{action}.html", html,
                               json.dumps({"readings": data, "action": action}), PROBE)
        if (result.get("settingsOpen") and result.get("listRequests") == 1
                and result.get("deleteRequests") == ["/sd/clear?" + path]
                and result.get("error") == "SD-Dateien konnten nicht geloescht werden."):
            print(f"PASS {source.name}: {action} HTTP 500 shows an SD panel error without refreshing")
        else:
            print(f"FAIL {source.name}: {action} HTTP 500 should show an SD panel error without refreshing: {result}")
            failed = True
    return not failed


with tempfile.TemporaryDirectory(prefix="sd-delete-") as directory:
    build = pathlib.Path(directory)
    binary = build / "sd_delete"
    failed = False
    for source in sources:
        text = source.read_text()
        paths = re.findall(r"^static constexpr char sd\w+Path\[\] = .+;", text, re.M)
        handler = re.search(r"^void handleSDDelete\(\).*?(?=^static bool publishHaDiscovery\()", text, re.M | re.S).group()
        (build / "sd_delete_paths.h").write_text("\n".join([*paths, handler]))
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(build), str(root / "test/sd_delete.cpp"), "-o", str(binary)], check=True)
        failed |= subprocess.run([str(binary), source.name]).returncode != 0
        failed |= not check_dashboard(source, text, build)
    sys.exit(failed)
