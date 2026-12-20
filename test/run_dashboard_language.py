#!/usr/bin/env python3
import pathlib
import tempfile

from playwright.sync_api import expect, sync_playwright

from run_dashboard_offline import chrome, dashboard_html, firmware_data, sources


def check_language(page, lang, label):
    settings = page.locator("#l-set")
    expect(settings).to_be_visible()
    expect(settings).to_have_text(label)
    expect(page.locator("html")).to_have_attribute("lang", lang)
    expect(page.locator(f"#l-set:lang({lang})")).to_be_visible()
    limits = ("AKTIVE GRENZWERTE (Info):", "Laden:", "Entladen:") if lang == "de" else (
        "ACTIVE LIMITS (Info):", "Charge:", "Discharge:"
    )
    for key, text in zip(("l-limits", "l-charge-limit", "l-discharge-limit"), limits):
        expect(page.locator(f"#{key}")).to_have_text(text)


def check(browser, source, build):
    text = source.read_text()
    html = dashboard_html(text)
    data = firmware_data(text, build)
    page = browser.new_page()
    try:
        page.route("http://topband.test/", lambda r: r.fulfill(content_type="text/html", body=html))
        page.route("http://topband.test/data", lambda r: r.fulfill(content_type="application/json", body=data))
        page.goto("http://topband.test/")
        page.locator("#l-set").click()
        check_language(page, "de", "Einstellungen & Tools")
        toggle = page.locator("#btnLang")
        toggle.click()
        check_language(page, "en", "Settings & Tools")
        toggle.click()
        check_language(page, "de", "Einstellungen & Tools")
        toggle.click()
        check_language(page, "en", "Settings & Tools")
        page.reload()
        check_language(page, "de", "Einstellungen & Tools")
    finally:
        page.close()
    print(f"{source.name}: html lang, inherited language and settings text match DE → EN → DE → EN → reload DE")


if __name__ == "__main__":
    if not chrome:
        raise SystemExit("Set CHROME to a Chrome/Chromium executable")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome)
        for source in sources:
            check(browser, source, pathlib.Path(tmp))
        browser.close()
