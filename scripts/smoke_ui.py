"""Optional real-browser smoke check. Requires playwright and an installed browser.

Windows uses the installed Microsoft Edge; other platforms use Playwright's
Chromium. Start `python -m gateeval serve` in a separate terminal first.
"""

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get("GATEEVAL_TEST_URL", "http://127.0.0.1:8787")
OUTPUT = Path("artifacts")
OUTPUT.mkdir(exist_ok=True)

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="msedge" if os.name == "nt" else "chromium", headless=True)
    page = browser.new_page(viewport={"width":1440, "height":1080}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.goto(URL)
    page.wait_for_selector("#run-selector")
    runs = page.request.get(URL + "/api/runs").json()
    baseline = next(r for r in runs if r["metadata"]["agent"] == "baseline")
    page.select_option("#run-selector", baseline["id"])
    page.wait_for_selector(".verdict.blocked")
    page.select_option("#case-filter", "failed")
    assert page.locator("tr.case-row").count() == 19
    page.fill("#case-search", "exact-day-30")
    assert page.locator("tr.case-row").count() == 1
    page.locator(".case-button").click()
    page.wait_for_selector("#drawer:not([hidden])")
    assert page.locator("#drawer-title").inner_text() == "exact-day-30"
    page.keyboard.press("Escape")
    assert page.locator("#drawer").is_hidden()
    page.click('[data-page="compare"]')
    page.wait_for_selector(".comparison-result .cards")
    assert "19" in page.locator(".comparison-result .cards").inner_text()
    page.click('[data-page="dataset"]')
    assert page.locator(".dataset-card").count() == 24
    page.click('[data-page="methods"]')
    assert page.locator(".guide tbody tr").count() == 7
    page.click('[data-page="runs"]')
    assert page.locator(".run-card").count() >= 2
    page.click("#demo-button")
    page.wait_for_selector("#notification:not([hidden])")
    page.wait_for_selector(".verdict:not(.blocked)")
    page.fill("#case-search", "")
    page.select_option("#case-filter", "all")
    assert page.locator("tr.case-row").count() == 24
    page.screenshot(path=str(OUTPUT / "dashboard-desktop.png"))
    page.locator(".case-button").first.click()
    page.wait_for_selector("#drawer:not([hidden])")
    page.screenshot(path=str(OUTPUT / "trace-inspector.png"))
    page.keyboard.press("Escape")
    page.set_viewport_size({"width":390, "height":844})
    page.screenshot(path=str(OUTPUT / "dashboard-mobile.png"), full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflows horizontally"
    assert not errors, errors
    (OUTPUT / "browser-smoke.json").write_text(json.dumps({"passed":True, "console_errors":errors,
        "checks":["run selection", "failed filter", "search", "trace drawer", "keyboard close", "comparison", "dataset", "guide", "history", "demo", "responsive layout"]}, indent=2), encoding="utf-8")
    print("Browser smoke passed: filtering, trace, comparison, dataset, history, demo and mobile layout.")
    browser.close()
