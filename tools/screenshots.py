"""Optional: regenerate docs/screens with headless Chromium.

Needs `pip install playwright` (and `playwright install chromium`, or set CHROMIUM_PATH to an existing browser)
and a running app (`make run`). Usage: python tools/screenshots.py
"""

import os

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("APP_URL", "http://127.0.0.1:8000/")
OUT_DIR = "docs/screens"
DESKTOP, PHONE = (1100, 900), (360, 800)


class Shooter:
    """One browser page that saves screenshots and collects console errors."""

    def __init__(self, page):
        self.page, self.errors = page, []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))

    def open(self, query: str = "", wait_for: str | None = None):
        self.page.goto(BASE_URL + query)
        if wait_for:
            self.page.wait_for_selector(wait_for)
        else:
            self.page.wait_for_timeout(500)

    def ask(self, question: str, wait_for: str):
        self.page.fill("#q", question)
        self.page.click("button[type=submit]")
        self.page.wait_for_selector(wait_for)

    def shot(self, name: str, size=DESKTOP):
        self.page.set_viewport_size({"width": size[0], "height": size[1]})
        self.page.wait_for_timeout(400)
        self.page.screenshot(path=f"{OUT_DIR}/{name}.png", full_page=True)


def desktop_shots(s: Shooter):
    s.open("?as=U002")  # sales head: total sales, both definitions
    s.ask("total company sales this year", ".headline")
    s.page.wait_for_timeout(500)
    s.page.check("[data-both]")
    s.shot("01-ask-sales-both")

    s.open("?as=U042&tab=brief", "#dsel")  # territory manager: brief in Marathi
    s.page.select_option("#lsel", "mr")
    s.page.wait_for_selector("#copy")
    s.page.wait_for_timeout(500)
    s.shot("02-brief-D1100-marathi")

    s.open("?as=U005&tab=pack", ".list")  # regional manager: Monday pack
    s.shot("03-monday-pack-br-south")

    s.open("?as=U002&tab=bridge", "svg")
    s.shot("04-bridge-india-q2")

    s.open("?as=U002&tab=health", "table")
    s.shot("05-data-health")

    s.open("?as=U022")  # guardrail: a refusal
    s.ask("What were sales in BR-S02?", ".refuse")
    s.shot("06-refusal")


def phone_dark_shots(s: Shooter):
    s.page.emulate_media(color_scheme="dark")
    s.open("?as=U042&tab=brief", "#copy")
    s.shot("07-brief-mobile-dark", PHONE)
    s.open("?as=U005&tab=pack", ".list")
    s.shot("08-pack-mobile-dark", PHONE)
    s.open("?as=U002")
    s.ask("return rate in BR-South FY26", ".headline")
    s.shot("09-ask-returns-mobile-dark", PHONE)


def main():
    executable = os.environ.get("CHROMIUM_PATH")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable) if executable else p.chromium.launch()
        shooter = Shooter(browser.new_page(viewport={"width": DESKTOP[0], "height": DESKTOP[1]}))
        desktop_shots(shooter)
        phone_dark_shots(shooter)
        width = shooter.page.evaluate("document.documentElement.scrollWidth")
        print("scrollWidth at 360:", width, "errors:", shooter.errors)
        browser.close()


if __name__ == "__main__":
    main()
