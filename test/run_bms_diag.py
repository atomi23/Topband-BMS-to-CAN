#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, root


SECTIONS = ("manufacturer", "date", "alarm", "system", "historical", "analog")
SAMPLES = (
    ("hw", "Test"), ("year", 2026), ("status_count", 1),
    ("module_high_v", 57.6), ("event", 1), ("pack_v", 50.0),
)


def build_handler(text, build):
    types = [
        r"^#define (?:TB_INFO_MAX|MAX_BMS) \d+$",
        r"^struct TB(?:Frame|Date|SysParam|AlarmInfoParsed|AnalogDiag) \{.*?^\};",
        r"^(?:uint64_t|unsigned long|uint8_t) g_bms_alarm_\w+\[MAX_BMS\];",
    ]
    functions = [
        r"^uint16_t get_u16\(.*?\}$",
        r"^const uint64_t TB_CRITICAL_ALARM_MASK =[^;]+;",
    ] + [
        rf"^(?:const )?\w+\*? {name}\([^;]*?\) \{{.*?^\}}" for name in (
            "tbSelectSocValue", "tbKelvin10ToC", "tbParseManufacturerFromFrame",
            "tbParseDateFromFrame", "tbParseAlarmInfoFromFrame", "tbParseSystemParameterFromFrame",
            "tbParseHistoricalFirstFromFrame", "tbParseAnalogDiagFromFrame", "tbAlarmBitName",
            "tbHasCriticalAlarm", "jsonEscape", "u64Hex", "tbBuildAutoCfgSuggestion",
            "tbSystemParamPlausible", "svcParseBmsId", "svcArgFloat", "handleServiceBmsDiag",
        )
    ]
    for header, patterns in (("bms_diag_types.h", types), ("bms_diag_paths.h", functions)):
        (build / header).write_text("\n".join(
            part for pattern in patterns for part in re.findall(pattern, text, re.M | re.S)
        ) + "\n")
    binary = build / "bms_diag"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(build), str(root / "test/bms_diag.cpp"), "-o", str(binary)], check=True)
    return binary


def host_case(binary, name, mask, invalid_system=False):
    status, content_type, body = subprocess.check_output(
        [str(binary), str(mask), *(["invalid"] if invalid_system else [])], text=True,
    ).splitlines()
    result = json.loads(body)
    usable = mask if not invalid_system else 0
    assert status == "200" and content_type == "application/json" and result["id"] == 0, result
    for index, (section, (field, value)) in enumerate(zip(SECTIONS, SAMPLES)):
        actual = result[section]
        expected_ok = bool(usable & (1 << index))
        assert actual["ok"] is expected_ok, actual
        if expected_ok:
            assert actual[field] == value, actual
        else:
            error = "system parameter out of plausible range" if invalid_system and section == "system" else "No response"
            assert actual["err"] == error, actual
    assert result["autocfg"]["ok"] is bool(usable & (1 << SECTIONS.index("system"))), result
    passed = result["ok"] is bool(usable)
    print(f"{'PASS' if passed else 'FAIL'} host {name}: HTTP {status}, ok={result['ok']} (expected {bool(usable)})")
    return passed, body


def check_browser(browser, html, dashboard, responses, screenshot):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    scenario = "all fail"

    def route(request):
        url = urlsplit(request.request.url)
        if url.path == "/":
            request.fulfill(content_type="text/html", body=html)
        elif url.path == "/data":
            request.fulfill(content_type="application/json", body=dashboard)
        elif url.path == "/svc/bms":
            assert parse_qs(url.query)["id"] == ["0"]
            request.fulfill(content_type="application/json", body=responses[scenario])
        else:
            request.fulfill(status=404)

    try:
        page.route("**/*", route)
        page.goto("http://topband.test/")
        page.locator("#l-svc").click()
        page.locator("#svc_bms").select_option("0")
        passed = True
        cases = (
            ("all fail", "DE", "Service-Lesen fehlgeschlagen"),
            ("manufacturer only", "DE", "Service-Daten geladen"),
            ("all succeed", "DE", "Service-Daten geladen"),
            ("all fail", "EN", "Service read failed"),
        )
        for scenario, language, expected in cases:
            if page.locator("#btnLang").inner_text() != language:
                page.locator("#btnLang").click()
            page.locator("#l-svc-read").click()
            page.wait_for_function("document.getElementById('svc_out').textContent !== ''")
            actual = page.locator("#svc_stat").inner_text()
            assert json.loads(page.locator("#svc_out").inner_text()) == json.loads(responses[scenario])
            correct = actual == expected
            print(f"{'PASS' if correct else 'FAIL'} Chrome {scenario} [{language}]: {actual!r} (expected {expected!r})")
            passed &= correct
            if screenshot and scenario == "all fail" and language == "DE":
                page.locator("#l-svc").locator("..").screenshot(path=screenshot)
        return passed
    finally:
        page.close()


def check_set_time_browser(browser, html, dashboard, diag_ok_body, diag_fail_body, blank_pack_screenshot):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    diag_by_id = {
        "0": diag_ok_body,
        "1": json.dumps({**json.loads(diag_ok_body), "id": 1}),
    }
    requests = []
    pending_time_routes = []
    pending_apply_routes = []
    pending_read_routes = []
    defer_read = False
    data_available = False
    time_ok = json.dumps({"ok": True, "id": 0, "set": {
        "year": 2026, "month": 12, "day": 12, "hour": 9, "minute": 30, "second": 0,
    }})

    def route(request):
        url = urlsplit(request.request.url)
        if url.path == "/":
            request.fulfill(content_type="text/html", body=html)
        elif url.path == "/data":
            if data_available:
                request.fulfill(content_type="application/json", body=dashboard)
            else:
                request.fulfill(status=503, body="Unavailable")
        elif url.path == "/svc/bms/time/set":
            pack_id = parse_qs(url.query).get("id", [""])[0]
            requests.append((url.path, pack_id))
            if data_available:
                pending_time_routes.append(request)
            else:
                request.fulfill(content_type="application/json", body=time_ok)
        elif url.path == "/svc/autocfg/apply":
            pack_id = parse_qs(url.query).get("id", [""])[0]
            requests.append((url.path, pack_id))
            if data_available:
                pending_apply_routes.append(request)
            else:
                request.fulfill(content_type="application/json", body='{"ok":false}')
        elif url.path == "/svc/bms":
            pack_id = parse_qs(url.query).get("id", [""])[0]
            requests.append((url.path, pack_id))
            if defer_read:
                pending_read_routes.append(request)
            else:
                request.fulfill(content_type="application/json", body=diag_by_id[pack_id])
        else:
            request.fulfill(status=404)

    def wait_pending(queue, label):
        for _ in range(100):
            if queue:
                return queue.pop(0)
            page.wait_for_timeout(10)
        raise AssertionError(f"timed out waiting for {label}")

    def wait_pending_time():
        return wait_pending(pending_time_routes, "/svc/bms/time/set")

    try:
        page.route("**/*", route)
        with page.expect_response(lambda response: urlsplit(response.url).path == "/data" and response.status == 503):
            page.goto("http://topband.test/")
            page.locator("#l-svc").click()
        select = page.locator("#svc_bms")
        assert select.input_value() == "" and select.locator("option").count() == 0
        buttons = [page.locator(f"#l-svc-{action}") for action in ("read", "settime", "apply")]
        disabled = [button.is_disabled() for button in buttons]
        if blank_pack_screenshot:
            page.locator("#l-svc").locator("..").screenshot(path=blank_pack_screenshot)
        # Call the handlers directly to test the guard independently of disabled buttons.
        page.evaluate("""async () => {
            await svcRead();
            await svcSetTime();
            await svcApplyAuto();
        }""")
        passed = all(disabled) and not requests
        print(f"{'PASS' if passed else 'FAIL'} Chrome blank pack after /data 503: disabled={disabled}, requests={requests}")

        data_available = True
        page.wait_for_function("document.getElementById('svc_bms').options.length >= 2")
        assert select.input_value() == "0" and all(button.is_enabled() for button in buttons)
        time_fail = json.dumps({"ok": False, "err": "No response"})

        # 1. Switch selector 0 -> 1 while Set Time on 0 is pending
        requests.clear()
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-settime").click()
        pending = wait_pending_time()
        page.locator("#svc_bms").select_option("1")
        pending.fulfill(status=200, content_type="application/json", body=time_ok)
        page.wait_for_function(
            "document.getElementById('svc_stat').textContent === 'Service-Daten geladen'"
            " && document.getElementById('svc_out').textContent.includes('manufacturer')"
        )
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = (
            requests == [("/svc/bms/time/set", "0"), ("/svc/bms", "0")]
            and out.get("id") == 0
            and page.locator("#svc_bms").input_value() == "1"
        )
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time switch 0->1: requests={requests}, out.id={out.get('id')}")
        passed &= ok

        # 2. Stay on 0 while Set Time on 0 is pending
        requests.clear()
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-settime").click()
        pending = wait_pending_time()
        pending.fulfill(status=200, content_type="application/json", body=time_ok)
        page.wait_for_function(
            "document.getElementById('svc_stat').textContent === 'Service-Daten geladen'"
            " && document.getElementById('svc_out').textContent.includes('manufacturer')"
        )
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = requests == [("/svc/bms/time/set", "0"), ("/svc/bms", "0")] and out.get("id") == 0
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time stay on 0: requests={requests}, out.id={out.get('id')}")
        passed &= ok

        # 3. Failed Set Time response must not trigger a follow-up read
        requests.clear()
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-settime").click()
        pending = wait_pending_time()
        page.locator("#svc_bms").select_option("1")
        pending.fulfill(status=500, content_type="application/json", body=time_fail)
        page.wait_for_function("document.getElementById('svc_stat').textContent === 'Uhr setzen fehlgeschlagen'")
        page.wait_for_timeout(150)
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = requests == [("/svc/bms/time/set", "0")] and out == {"ok": False, "err": "No response"}
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time failure: requests={requests}, out={out}")
        passed &= ok

        # 4. Newer Read on pack 1 while Set Time on pack 0 is pending must not be clobbered
        requests.clear()
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-settime").click()
        pending = wait_pending_time()
        page.locator("#svc_bms").select_option("1")
        page.locator("#l-svc-read").click()
        page.wait_for_function(
            "document.getElementById('svc_stat').textContent === 'Service-Daten geladen'"
            " && document.getElementById('svc_out').textContent.includes('\"id\": 1')"
        )
        pending.fulfill(status=200, content_type="application/json", body=time_ok)
        page.wait_for_timeout(150)
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = requests == [("/svc/bms/time/set", "0"), ("/svc/bms", "1")] and out.get("id") == 1
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time superseded by Read 1: requests={requests}, out.id={out.get('id')}")
        passed &= ok

        # 5. Apply AutoCfg superseded by Read still syncs applied limits into settings form
        requests.clear()
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-apply").click()
        pending_apply = wait_pending(pending_apply_routes, "/svc/autocfg/apply")
        page.locator("#svc_bms").select_option("1")
        page.locator("#l-svc-read").click()
        page.wait_for_function(
            "document.getElementById('svc_stat').textContent === 'Service-Daten geladen'"
            " && document.getElementById('svc_out').textContent.includes('\"id\": 1')"
        )
        pending_apply.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True,
            "applied": {"cvl": 54.4, "chg": 45, "dis": 55},
        }))
        page.wait_for_function("document.getElementById('i_cvl').value === '54.4'")
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = (
            page.locator("#i_cvl").input_value() == "54.4"
            and page.locator("#i_chg").input_value() == "45"
            and page.locator("#i_dis").input_value() == "55"
            and page.locator("#chk_exp").is_checked()
            and out.get("id") == 1
        )
        print(f"{'PASS' if ok else 'FAIL'} Chrome apply superseded by Read 1: cvl={page.locator('#i_cvl').input_value()}, out.id={out.get('id')}")
        passed &= ok

        # 6. Acknowledged Set Time on pack 1 survives a failed readback.
        defer_read = True
        clock_write = {**json.loads(time_ok), "id": 1}
        diag_failure = {**json.loads(diag_fail_body), "id": 1}
        for failure, language, ack, read_failed in (
            ("diagnostic", "DE", "BMS-Uhr aktualisiert (BMS 1)", "Service-Lesen fehlgeschlagen"),
            ("HTTP", "EN", "BMS time updated (BMS 1)", "Service read failed"),
            ("network", "EN", "BMS time updated (BMS 1)", "Service read failed"),
        ):
            if page.locator("#btnLang").inner_text() != language:
                page.locator("#btnLang").click()
            requests.clear()
            page.locator("#svc_bms").select_option("1")
            page.locator("#l-svc-settime").click()
            pending = wait_pending_time()
            page.locator("#svc_bms").select_option("0")
            pending.fulfill(status=200, content_type="application/json", body=json.dumps(clock_write))
            readback = wait_pending(pending_read_routes, "/svc/bms")
            interim = page.locator("#svc_stat").inner_text()
            if failure == "diagnostic":
                readback.fulfill(content_type="application/json", body=json.dumps(diag_failure))
            elif failure == "HTTP":
                readback.fulfill(status=503, body="")
            else:
                readback.abort()
            page.wait_for_function(
                "(text) => document.getElementById('svc_stat').textContent.includes(text)", arg=read_failed
            )
            status = page.locator("#svc_stat").inner_text()
            out = json.loads(page.locator("#svc_out").inner_text() or "{}")
            diag = out.get("readback", {})
            ok = (
                requests == [("/svc/bms/time/set", "1"), ("/svc/bms", "1")]
                and ack in interim and ack in status
                and out.get("clock_write") == clock_write and diag.get("ok") is False
            )
            if failure == "diagnostic":
                ok &= diag == diag_failure
            elif failure == "HTTP":
                ok &= diag.get("http_status") == 503
            else:
                ok &= bool(diag.get("err"))
            print(
                f"{'PASS' if ok else 'FAIL'} Chrome set-time {failure} readback [{language}]: "
                f"requests={requests}, status={status!r}, details={list(out)}"
            )
            passed &= ok

        page.locator("#btnLang").click()
        status = page.locator("#svc_stat").inner_text()
        ok = "BMS-Uhr aktualisiert (BMS 1)" in status and "Service-Lesen fehlgeschlagen" in status
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time readback language switch: status={status!r}")
        passed &= ok

        # 7. A late failed readback must not replace a newer standalone read.
        requests.clear()
        page.locator("#svc_bms").select_option("1")
        page.locator("#l-svc-settime").click()
        wait_pending_time().fulfill(content_type="application/json", body=json.dumps(clock_write))
        readback = wait_pending(pending_read_routes, "/svc/bms")
        defer_read = False
        page.locator("#svc_bms").select_option("0")
        page.locator("#l-svc-read").click()
        page.wait_for_function("document.getElementById('svc_stat').textContent === 'Service-Daten geladen'")
        readback.fulfill(content_type="application/json", body=json.dumps(diag_failure))
        page.wait_for_timeout(150)
        status = page.locator("#svc_stat").inner_text()
        out = json.loads(page.locator("#svc_out").inner_text())
        ok = (
            requests == [("/svc/bms/time/set", "1"), ("/svc/bms", "1"), ("/svc/bms", "0")]
            and status == "Service-Daten geladen" and out == json.loads(diag_ok_body)
        )
        print(f"{'PASS' if ok else 'FAIL'} Chrome set-time readback superseded by Read 0: requests={requests}, status={status!r}")
        passed &= ok

        return passed
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sketch", type=Path, nargs="*", default=sorted(root.glob("TopbandV2_09_*.ino")))
    parser.add_argument("--screenshot", type=Path, help="save the all-fail Chrome view (one sketch only)")
    parser.add_argument("--blank-pack-screenshot", type=Path, help="save the blank pack Chrome view (one sketch only)")
    args = parser.parse_args()
    if args.screenshot and len(args.sketch) != 1:
        parser.error("--screenshot requires one sketch")
    if args.blank_pack_screenshot and len(args.sketch) != 1:
        parser.error("--blank-pack-screenshot requires one sketch")

    passed = True
    with tempfile.TemporaryDirectory(prefix="bms-diag-") as directory, sync_playwright() as playwright:
        build = Path(directory)
        browser = playwright.chromium.launch(executable_path=chrome)
        for source in args.sketch:
            print(source.name, flush=True)
            text = source.read_text()
            binary = build_handler(text, build)
            scenarios = [("all fail", 0), ("all succeed", 63)]
            scenarios += [(f"{section} only", 1 << index) for index, section in enumerate(SECTIONS)]
            responses = {}
            for scenario, mask in scenarios:
                correct, responses[scenario] = host_case(binary, scenario, mask)
                passed &= correct
            correct, _ = host_case(binary, "implausible system reply only", 1 << SECTIONS.index("system"), True)
            passed &= correct
            html = dashboard_html(text)
            dashboard = firmware_data(text, build)
            passed &= check_browser(browser, html, dashboard, responses, args.screenshot)
            passed &= check_set_time_browser(browser, html, dashboard, responses["all succeed"],
                                             responses["all fail"], args.blank_pack_screenshot)
        browser.close()
    return not passed


if __name__ == "__main__":
    raise SystemExit(main())
