#!/usr/bin/env python3
import json
import pathlib
import tempfile

from playwright.sync_api import expect, sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, sources


def open_dashboard(tab, html, data):
    url = "http://topband.test"
    tab.route(f"{url}/", lambda route: route.fulfill(content_type="text/html", body=html))
    tab.route(f"{url}/data", lambda route: route.fulfill(json=data))
    tab.goto(url)
    expect(tab.locator("#t-soc")).to_have_text("80.0%")
    expect(tab.locator("#i_theme")).to_have_value(str(data["config"]["theme"]))


def select_theme(tab, theme, theme_class):
    tab.locator("#i_theme").select_option(theme)
    tab.wait_for_function("name => document.body.classList.contains(name)", arg=theme_class)


def wait_for_soc_gradient(tab, color, soc):
    tab.wait_for_function(
        "expected => getComputedStyle(document.body).backgroundImage === expected",
        arg=f"linear-gradient(to top, {color} {soc}%, rgb(17, 17, 17) {soc}%)",
    )


def check(browser, source, build):
    text = source.read_text()
    data = json.loads(firmware_data(text, build))
    tab = browser.new_page()
    try:
        open_dashboard(tab, dashboard_html(text), data)
        saved_background = tab.locator("body").evaluate(
            "body => getComputedStyle(body).backgroundImage"
        )
        tab.locator("#l-set").click()
        select_theme(tab, "3", "theme-live")
        wait_for_soc_gradient(tab, "rgb(6, 95, 70)", 80)

        select_theme(tab, "4", "theme-cyber")
        body = tab.locator("body")
        inline_background = body.evaluate("body => body.style.background")
        assert not inline_background, f"Cyber kept the inline Live background: {inline_background}"
        expect(body).to_have_css("background-image", saved_background)

        data["victron"]["avg_soc"] = 35
        select_theme(tab, "3", "theme-live")
        wait_for_soc_gradient(tab, "rgb(180, 83, 9)", 35)
        expect(tab.locator("#t-soc")).to_have_text("35.0%")
    finally:
        tab.close()
    print(f"{source.name}: Live → Cyber restores the saved palette; returning to Live uses the new SOC")


if __name__ == "__main__":
    if not chrome:
        raise SystemExit("Set CHROME to a Chrome/Chromium executable")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome)
        for source in sources:
            check(browser, source, pathlib.Path(tmp))
        browser.close()
