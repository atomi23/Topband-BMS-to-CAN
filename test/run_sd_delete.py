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


LIST_PROBE = """<script>
const {readings, empty} = %s;
Object.assign(readings, {sd_ok: true, sd_supported: true});
let listRequests = 0;
const unexpectedRequests = [];
const errors = [];
addEventListener('unhandledrejection', event => errors.push(String(event.reason)));
window.fetch = async url => {
  if (url === '/data') return {ok: true, json: async () => structuredClone(readings)};
  if (url === '/sd/list') {
    listRequests++;
    if (!empty) {
      if (listRequests === 1) return {ok: false, status: 503, json: async () => []};
      if (listRequests === 2) throw new TypeError('Failed to fetch');
      if (listRequests === 3) return {ok: true, json: async () => JSON.parse('invalid JSON')};
    }
    return {ok: true, json: async () => empty ? [] : [{name: 'log.csv', size: 1024}]};
  }
  unexpectedRequests.push(url);
};
addEventListener('DOMContentLoaded', async () => {
  const settings = document.getElementById('l-set').parentElement;
  settings.open = true;
  const states = [];
  for (let i = 0; i < (empty ? 2 : 5); i++) {
    update();
    await new Promise(resolve => setTimeout(resolve, 0));
    states.push({
      status: document.getElementById('sd_stat').innerText,
      files: document.querySelector('#fileTable td')?.innerText || '',
      listRequests
    });
  }
  document.body.dataset.probe = JSON.stringify({
    states, errors, unexpectedRequests, settingsOpen: settings.open,
    reloaded: performance.getEntriesByType('navigation')[0].type === 'reload'
  });
});
</script>"""


LIST_REFRESH_PROBE = """<script>
const readings = %s;
Object.assign(readings, {sd_ok: true, sd_supported: true});
const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));
let files = [];
let listRequests = 0;
const downloads = [];
const unexpectedRequests = [];
const errors = [];
addEventListener('unhandledrejection', event => errors.push(String(event.reason)));
window.open = url => downloads.push(url);
window.fetch = async url => {
  if (url === '/data') return {ok: true, json: async () => structuredClone(readings)};
  if (url === '/sd/list') {
    listRequests++;
    return {ok: true, json: async () => structuredClone(files)};
  }
  unexpectedRequests.push(url);
};
addEventListener('DOMContentLoaded', async () => {
  const settings = document.getElementById('l-set').parentElement;
  const field = document.getElementById('i_ntp');
  const snapshot = () => ({
    status: document.getElementById('sd_stat').innerText,
    files: document.querySelector('#fileTable td')?.innerText || '',
    listRequests
  });
  settings.open = true;
  update();
  await nextTask();
  const initial = snapshot();
  field.value = 'unsaved.example';
  files = [{name: 'log.csv', size: 1024}];
  for (let i = 0; i < 3; i++) {
    update();
    await nextTask();
  }
  const afterPolls = snapshot();
  const refresh = document.getElementById('btn-sd-refresh');
  const button = refresh && {visible: refresh.getClientRects().length > 0, text: refresh.innerText};
  refresh?.click();
  await nextTask();
  document.querySelector('#fileTable button')?.click();
  document.body.dataset.probe = JSON.stringify({
    initial, afterPolls, button, afterRefresh: snapshot(), downloads, errors,
    unexpectedRequests, settingsOpen: settings.open, unsaved: field.value,
    reloaded: performance.getEntriesByType('navigation')[0].type === 'reload'
  });
});
</script>"""


LIST_LANGUAGE_PROBE = """<script>
const readings = %s;
Object.assign(readings, {sd_ok: true, sd_supported: true});
const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));
let files = [];
let listRequests = 0;
const confirms = [];
const unexpectedRequests = [];
const errors = [];
addEventListener('unhandledrejection', event => errors.push(String(event.reason)));
window.confirm = message => {
  confirms.push(message);
  return false;
};
window.fetch = async url => {
  if (url === '/data') return {ok: true, json: async () => structuredClone(readings)};
  if (url === '/sd/list') {
    listRequests++;
    return {ok: true, json: async () => structuredClone(files)};
  }
  unexpectedRequests.push(url);
};
addEventListener('DOMContentLoaded', async () => {
  const settings = document.getElementById('l-set').parentElement;
  const snapshot = () => ({
    files: document.querySelector('#fileTable td')?.innerText || '',
    listRequests
  });
  const switchLanguage = async () => {
    toggleLang();
    update();
    await nextTask();
  };
  settings.open = true;
  update();
  await nextTask();
  const initial = snapshot();
  await switchLanguage();
  const switched = snapshot();
  files = [{name: 'log.csv', size: 1024}];
  document.getElementById('btn-sd-refresh').click();
  await nextTask();
  document.querySelector('#fileTable button:last-child').click();
  await switchLanguage();
  document.querySelector('#fileTable button:last-child').click();
  document.body.dataset.probe = JSON.stringify({
    initial, switched, afterSwitchBack: snapshot(), confirms, errors, unexpectedRequests,
    reloaded: performance.getEntriesByType('navigation')[0].type === 'reload'
  });
});
</script>"""

LIST_DEADLINE_PROBE = """<script>
const {readings, scenario} = %s;
Object.assign(readings, {sd_ok: true, sd_supported: true});
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
let listRequests = 0;
let dataRequests = 0;
let bodyStarted = false;
const aborted = [];
const unexpectedRequests = [];
const errors = [];
addEventListener('unhandledrejection', event => errors.push(String(event.reason)));
window.fetch = async (url, {signal} = {}) => {
  if (url === '/data') {
    dataRequests++;
    return {ok: true, json: async () => structuredClone(readings)};
  }
  if (url === '/sd/list') {
    const id = ++listRequests;
    const stall = () => new Promise((_, reject) => {
      signal?.addEventListener('abort', () => {
        aborted.push(id);
        reject(signal.reason);
      }, {once: true});
    });
    if (id === 1) {
      if (scenario !== 'body') return stall();
      await wait(3000);
      return {ok: true, json: () => {
        bodyStarted = true;
        return stall();
      }};
    }
    if (scenario === 'replacement') await wait(4500);
    if (signal?.aborted) throw signal.reason;
    return {ok: true, json: async () => [{name: 'log.csv', size: 1024}]};
  }
  unexpectedRequests.push(url);
};
addEventListener('DOMContentLoaded', async () => {
  const settings = document.getElementById('l-set').parentElement;
  settings.open = true;
  const snapshot = () => ({
    status: document.getElementById('sd_stat').innerText,
    files: document.querySelector('#fileTable td')?.innerText || '',
    listRequests
  });
  update();
  await wait(1000);
  if (scenario === 'replacement') loadFiles();
  await wait(3500);
  const pending = snapshot();
  const liveWhilePending = dataRequests >= 3 && document.getElementById('dataWarning').hidden;
  await wait(750);
  const deadline = snapshot();
  await wait(1250);
  document.body.dataset.probe = JSON.stringify({
    pending, deadline, recovered: snapshot(), liveWhilePending, bodyStarted, aborted,
    errors, unexpectedRequests, settingsOpen: settings.open,
    reloaded: performance.getEntriesByType('navigation')[0].type === 'reload'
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
    list_error = {"status": "Status: SD-Dateien konnten nicht geladen werden.", "files": ""}
    recovered = {"status": "Status: OK", "files": "log.csv", "listRequests": 4}
    empty_list = {"status": "Status: OK", "files": "Keine Dateien gefunden.", "listRequests": 1}
    for empty, expected, label in [
        (False, [dict(list_error, listRequests=i) for i in range(1, 4)] + [recovered] * 2,
         "HTTP/network/JSON failures show an error and recover without reloading"),
        (True, [empty_list] * 2, "a successful empty list shows no files without retrying"),
    ]:
        result = browser_probe(build / f"list-{empty}.html", html,
                               json.dumps({"readings": data, "empty": empty}), LIST_PROBE)
        if result == {"states": expected, "errors": [], "unexpectedRequests": [],
                      "settingsOpen": True, "reloaded": False}:
            print(f"PASS {source.name}: {label}")
        else:
            print(f"FAIL {source.name}: {label}: {result}")
            failed = True
    result = browser_probe(build / "list-refresh.html", html, json.dumps(data), LIST_REFRESH_PROBE)
    expected = {
        "initial": empty_list, "afterPolls": empty_list,
        "button": {"visible": True, "text": "Dateiliste aktualisieren"},
        "afterRefresh": dict(recovered, listRequests=2), "downloads": ["/sd/download?file=/log.csv"],
        "errors": [], "unexpectedRequests": [], "settingsOpen": True, "unsaved": "unsaved.example",
        "reloaded": False,
    }
    label = "refresh finds and can download a new log.csv without reloading or losing unsaved settings"
    print(f"{'PASS' if result == expected else 'FAIL'} {source.name}: {label}: {result}")
    failed |= result != expected
    result = browser_probe(build / "list-language.html", html, json.dumps(data), LIST_LANGUAGE_PROBE)
    expected = {
        "initial": {"files": "Keine Dateien gefunden.", "listRequests": 1},
        "switched": {"files": "No files found.", "listRequests": 1},
        "afterSwitchBack": {"files": "log.csv", "listRequests": 2},
        "confirms": ["Delete file: log.csv?", "Datei loeschen: log.csv?"],
        "errors": [], "unexpectedRequests": [], "reloaded": False,
    }
    label = "switching language translates the file list and delete prompt without reloading the list"
    print(f"{'PASS' if result == expected else 'FAIL'} {source.name}: {label}: {result}")
    failed |= result != expected
    for scenario in ("fetch", "body", "replacement"):
        result = browser_probe(build / f"list-{scenario}.html", html,
                               json.dumps({"readings": data, "scenario": scenario}),
                               LIST_DEADLINE_PROBE, budget=7000)
        replacing = scenario == "replacement"
        pending = {"status": "Status: OK", "files": "", "listRequests": 2 if replacing else 1}
        expected = {
            "pending": pending,
            "deadline": pending if replacing else dict(list_error, listRequests=1),
            "recovered": dict(recovered, listRequests=2),
            "liveWhilePending": True, "bodyStarted": scenario == "body", "aborted": [1],
            "errors": [], "unexpectedRequests": [], "settingsOpen": True, "reloaded": False,
        }
        label = ("replacing a stalled list leaves the new request active without showing an error"
                 if replacing else f"stalled list {scenario} times out, shows an error, and retries on polling")
        if result == expected:
            print(f"PASS {source.name}: {label}")
        else:
            print(f"FAIL {source.name}: {label}: {result}")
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
