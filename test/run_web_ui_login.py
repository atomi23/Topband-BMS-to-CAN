#!/usr/bin/env python3
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pathlib
import re
import subprocess
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, root


def check_routes(text, build):
    auth = re.search(r"^static bool hasWebUiAccess\(.*?^};", text, re.M | re.S)[0]
    save = re.search(r"^static bool saveWebUiPassword\(\) \{.*?^}", text, re.M | re.S)[0]
    settings = re.search(r"^void handleSave\(\) \{.*?^}", text, re.M | re.S)[0]
    assert "if (!saveWebUiPassword()) { preferences.end(); return; }" in settings
    load = re.search(r'^    if \(preferences\.begin\("gateway", true\)\) \{.*?^    }', text, re.M | re.S)[0]
    assert text.index("wm.protectPortal();") < text.index('wm.autoConnect("Victron-Gateway-Setup")')
    registrations = re.findall(r"^    (server\.on\(.+;)[ \t]*$", text, re.M)
    handlers = re.findall(r"^void (handle\w+)\(\) \{", text, re.M)
    stubs = [f"void {handler}() {{ ++server.calls; server.send(200); }}"
             for handler in handlers if handler != "handleSave"
             and any(re.search(rf"\b{handler}\b", route) for route in registrations)]
    (build / "web_ui_login_sketch.h").write_text("\n".join([
        "String g_web_ui_pass;", f"void loadPassword() {{ {load} }}",
        auth, save, *stubs,
        "void handleSave() { ++server.calls; if (saveWebUiPassword()) server.send(303); }",
        'void registerRoutes() { const char *headerKeys[] = {"Origin"};',
        "server.collectHeaders(headerKeys, 1);", *registrations, "}",
    ]))
    binary = build / "web_ui_login"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(build), str(root / "test/web_ui_login.cpp"), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


def check_dashboard(browser, html, data, password, evidence):
    authorization = "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()

    class Dashboard(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path not in ("/", "/data"):
                self.send_error(404)
                return
            if self.headers.get("Authorization") != authorization:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="Topband"')
                self.end_headers()
                return
            content_type, body = ("text/html", html) if self.path == "/" else ("application/json", data)
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Dashboard) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}"
        context = browser.new_context(http_credentials={"username": "admin", "password": password},
                                      viewport={"width": 1440, "height": 900})
        try:
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            with page.expect_response(lambda response: response.url == url + "/data" and response.ok) as result:
                assert page.goto(url).status == 200
            assert password not in result.value.text()
            expect(page.locator("#t-pwr")).to_have_text("1500 W")
            expect(page.locator("#l-save")).to_be_enabled()
            if evidence:
                page.screenshot(path=evidence / "topband-authenticated-dashboard.png")

            page.locator("#l-set").click()
            field = page.get_by_label("Neues Web-Passwort")
            clear = page.get_by_role("checkbox", name="Passwort löschen und Login deaktivieren")
            expect(field).to_be_visible()
            expect(field).to_have_attribute("type", "password")
            expect(field).to_have_value("")
            expect(clear).not_to_be_checked()
            page.locator("#l-web-pass-hint").scroll_into_view_if_needed()
            if evidence:
                page.screenshot(path=evidence / "topband-optional-login-settings.png")

            page.locator("#btnLang").click()
            expect(page.get_by_label("New Web UI password")).to_be_visible()
            field = page.get_by_label("New Web UI password")
            field.fill("changed-in-browser-fixture")
            page.get_by_role("checkbox", name="Clear password and disable login").check()
            fields = page.locator("#settings-form").evaluate(
                "form => Object.fromEntries(new FormData(form))")
            assert fields["web_pw"] == "changed-in-browser-fixture" and fields["web_pw_clear"] == "on"
            assert not errors, errors
        finally:
            context.close()
            server.shutdown()
            thread.join()
    print("PASS Chromium Basic login, live /data dashboard, blank password field and clear control (DE/EN)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sources", nargs="*", type=pathlib.Path)
    parser.add_argument("--evidence-dir", type=pathlib.Path)
    args = parser.parse_args()
    sources = args.sources or sorted(root.glob("TopbandV2_04_*.ino"))
    evidence_source = next((source for source in sources if source.name == "TopbandV2_04_source.ino"), sources[0])
    if args.evidence_dir:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="web-ui-login-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        for source in sources:
            print(source.name, flush=True)
            build = pathlib.Path(directory)
            text = source.read_text()
            check_routes(text, build)
            password = "web-ui-fixture-pass"
            data = firmware_data(text, build, web_password=password)
            html = dashboard_html(text)
            assert password not in data and '"web_pw"' not in data
            print("PASS firmware /data omits the configured password")
            check_dashboard(browser, html, data, password, args.evidence_dir if source == evidence_source else None)
        browser.close()


if __name__ == "__main__":
    main()
