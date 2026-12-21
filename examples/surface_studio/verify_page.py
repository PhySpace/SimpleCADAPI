"""Run the offline browser checks with Playwright and Chromium."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent


def check(page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
    page.on("request", lambda request: errors.append(request.url) if request.url.startswith("http") else None)
    page.goto((HERE / "index.html").as_uri())
    expect(page.locator("#status")).to_be_hidden()
    buttons = page.locator("#cases button")
    total = 0

    def snapshot():
        return page.locator("#model").screenshot()

    before = snapshot()
    page.locator("#solid").click()
    assert before != snapshot()
    page.locator("#zebra").click()
    page.locator("#focus").click()
    assert before != snapshot()
    page.locator("#home").click()
    page.locator("#direction").press("Home")
    expect(page.locator("#degrees")).to_have_text("0°")
    page.locator("#density").press("End")
    assert before != snapshot()
    page.locator("#sweep").click()
    first = snapshot()
    page.wait_for_timeout(250)
    assert first != snapshot()
    page.locator("#sweep").click()
    page.locator("#mark").click()
    marked = snapshot()
    page.locator("#mark").click()
    assert marked != snapshot()

    for idx, name in enumerate(["corner", "door", "fade", "tee", "repair", "window"]):
        buttons.nth(idx).click()
        expect(page.locator("#status")).to_be_hidden()
        page.locator("#allCode").click()
        expected = (HERE / "models" / (name + ".py")).read_text(encoding="utf-8")
        assert page.locator("#source").text_content() == expected
        with page.expect_download() as download:
            page.locator("#save").click()
        assert download.value.path().read_text(encoding="utf-8") == expected
        page.locator("#close").click()

        after = snapshot()
        page.locator("#compare").click()
        expect(page.locator("#status")).to_be_hidden()
        assert after != snapshot(), name
        page.locator("#compare").click()
        steps = page.locator("#steps button")
        for n in range(steps.count()):
            steps.nth(n).click()
            expect(page.locator("#status")).to_be_hidden()
            assert page.locator("#snippet").text_content() in expected
            assert page.locator("#stepName").text_content() in steps.nth(n).text_content()
            if page.locator("#readings").is_visible():
                page.locator("#metrics button").nth(2).click()
                page.locator("#join").select_option(index=0)
                page.locator("#plot").hover()
                expect(page.locator("#chartValue")).to_contain_text("%")
            if page.locator("#slice").count():
                page.locator("#slice").press("End")
                expect(page.locator("#height")).to_have_text("100% · 0 mm")
            total += 1
        page.locator("#expand").click()
        assert page.locator("#source").text_content() == page.locator("#snippet").text_content()
        page.keyboard.press("Escape")

    assert total == 25
    page.set_viewport_size({"width": 390, "height": 844})
    for i in range(buttons.count()):
        buttons.nth(i).click()
        expect(page.locator("#status")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate("document.querySelector('aside').scrollWidth <= innerWidth")
    assert not errors, errors
    print(f"{buttons.count()} cases, {total} steps, local scripts, 3D comparisons, plots and mobile checks passed")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROME_PATH"), args=["--enable-unsafe-swiftshader"])
        try:
            check(browser.new_page(viewport={"width": 1360, "height": 830}, offline=True))
        finally:
            browser.close()
