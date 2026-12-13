#!/usr/bin/env python3
import json
import pathlib
import sys
import tempfile

from run_dashboard_offline import browser_probe, dashboard_html, firmware_data, sources


PROBE = """<script>
const readings = %s;
Object.assign(readings.config, {cnt: 5, vic_en: true, mq_en: true});
Object.assign(readings.config, {easy: true, exp: false, chg: 22.95, dis: 37.53, maint_v: 50.45});
const {config, ...withoutConfig} = readings;
const {promise, resolve} = Promise.withResolvers();
let response = promise;
window.fetch = url => url === '/data' ? response : Promise.resolve({
    ok: true, json: async () => String(url).startsWith('/svc/autocfg/apply?')
      ? {ok: true, applied: {chg: 19.4, s_cel: 3.535}} : [], text: async () => '',
});

const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));
addEventListener('DOMContentLoaded', async () => {
  const save = document.getElementById('l-save');
  const form = save.form;
  document.getElementById('l-set').parentElement.open = true;
  const submissions = [];
  const snapshots = {locked: {}};
  const settingNames = [...form.elements].filter(control => control.name).map(control => control.name);
  snapshots.settingNames = settingNames;
  document.addEventListener('submit', e => {
    if (e.target !== form || e.defaultPrevented) return;
    e.preventDefault();  // Capture the real form submission without leaving the test page.
    const fields = new FormData(form);
    submissions.push({cnt: fields.get('cnt'), can: fields.has('vic_en'), mqtt: fields.has('mq_en')});
  });
  function attempt(stage, submitForm = false) {
    const before = submissions.length;
    if (submitForm) form.requestSubmit();
    else save.click();
    snapshots[stage] = {disabled: save.disabled, submissions: submissions.slice(before)};
    snapshots.locked[stage] = [...form.elements]
        .filter(control => control.name && control.matches(':disabled')).map(control => control.name);
  }
  const ok = data => Promise.resolve({ok: true, json: async () => data});
  const unavailable = {ok: false, status: 503};
  async function poll(nextResponse) {
    response = nextResponse;
    update();
    await nextTask();
  }

  attempt('initial');
  update();
  attempt('pending');
  form.elements.cnt.value = '3';
  attempt('programmatic', true);
  resolve(unavailable);
  await nextTask();
  attempt('failed');
  await poll(ok(withoutConfig));
  attempt('missing_config');
  await poll(ok({ ...withoutConfig, config: {} }));
  attempt('empty_config');
  await poll(ok(readings));
  snapshots.maintenancePrecision = {value: form.elements.maint_v.value,
    stepMismatch: form.elements.maint_v.validity.stepMismatch};
  attempt('maintenance_save');
  if (snapshots.maintenancePrecision.stepMismatch) form.elements.maint_v.value = '51';
  form.elements.easy.checked = false;
  snapshots.currentPrecision = {
    chg: form.elements.chg.value, dis: form.elements.dis.value,
    invalid: [form.elements.chg, form.elements.dis].filter(input => input.validity.stepMismatch)
        .map(input => input.name),
  };
  attempt('loaded');
  form.elements.cnt.value = '4';
  await poll(Promise.resolve(unavailable));
  attempt('later_failure');
  await poll(ok(readings));
  attempt('recovered_with_edit');

  window.confirm = () => true;
  form.elements.easy.checked = true;
  form.elements.exp.click();
  snapshots.selectExpert = {easy: form.elements.easy.checked, exp: form.elements.exp.checked};
  form.elements.easy.checked = false;
  form.elements.easy.click();
  snapshots.selectEasy = {easy: form.elements.easy.checked, exp: form.elements.exp.checked};

  form.elements.easy.checked = true;
  await svcApplyAuto();
  let manualSubmission = null;
  form.addEventListener('submit', () => {
    const fields = new FormData(form);
    manualSubmission = {easy: fields.has('easy'), exp: fields.has('exp'),
      chg: fields.get('chg'), cell: fields.get('s_cel')};
  }, {once: true});
  save.click();
  snapshots.manualApply = {
    easy: form.elements.easy.checked, exp: form.elements.exp.checked,
    cellStepMismatch: form.elements.s_cel.validity.stepMismatch, submission: manualSubmission,
  };
  document.body.dataset.probe = JSON.stringify(snapshots);
});
</script>"""


def check(source, build):
    text = source.read_text()
    snapshots = browser_probe(build / "settings.html", dashboard_html(text),
                              firmware_data(text, build), PROBE)
    early_stages = ("initial", "pending", "programmatic", "failed", "missing_config", "empty_config")
    expected = {stage: {"disabled": True, "submissions": []} for stage in early_stages}
    for stage, count in (("maintenance_save", "5"), ("loaded", "5"),
                         ("later_failure", "4"), ("recovered_with_edit", "4")):
        expected[stage] = {
            "disabled": False, "submissions": [{"cnt": count, "can": True, "mqtt": True}],
        }
    expected["currentPrecision"] = {"chg": "22.95", "dis": "37.53", "invalid": []}
    expected["maintenancePrecision"] = {"value": "50.45", "stepMismatch": False}
    expected["selectExpert"] = {"easy": False, "exp": True}
    expected["selectEasy"] = {"easy": True, "exp": False}
    expected["manualApply"] = {
        "easy": False, "exp": True, "cellStepMismatch": False,
        "submission": {"easy": False, "exp": True, "chg": "19.4", "cell": "3.535"},
    }
    failures = [f"{stage}: expected {state}, got {snapshots.get(stage)}"
                for stage, state in expected.items() if snapshots.get(stage) != state]
    sd_locked = [] if json.loads(firmware_data(text, build))["sd_supported"] else ["sd_en", "spy"]
    for stage, locked in snapshots["locked"].items():
        want = snapshots["settingNames"] if stage in early_stages else sd_locked
        if locked != want:
            failures.append(f"{stage}: expected locked settings {want}, got {locked}")
    if failures:
        print(f"FAIL {source.name}: " + "; ".join(failures))
        return False
    print(f"PASS {source.name}: keeps all {len(snapshots['settingNames'])} settings read-only until the first valid configuration")
    print(f"PASS {source.name}: blocks early saves, submits loaded values, preserves edits across poll failures")
    print(f"PASS {source.name}: submits settings with fractional BMS currents {snapshots['currentPrecision']}")
    print(f"PASS {source.name}: saves a 50.45 V maintenance target and switches Easy/Expert exclusively")
    print(f"PASS {source.name}: manual BMS Apply switches to Expert and submits {snapshots['manualApply']['submission']}")
    return True


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="dashboard-settings-save-") as directory:
        sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
