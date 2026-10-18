# Optional: regenerates docs/screens with headless Chromium. Needs `pip install playwright` and a running `make run`.
import glob

from playwright.sync_api import sync_playwright

exe = (
    glob.glob("/home/ayaan/.cache/ms-playwright/chromium-1228/*/chrome")[0]
    if glob.glob("/home/ayaan/.cache/ms-playwright/chromium-1228/*/chrome")
    else None
)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1100, "height": 900})
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    base = "http://127.0.0.1:8000/"

    def shot(name, w=1100, h=900, full=True):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(400)
        pg.screenshot(path=f"docs/screens/{name}.png", full_page=full)

    # hero 3: sales head asks total sales
    pg.goto(base + "?as=U002")
    pg.wait_for_timeout(600)
    pg.fill("#q", "total company sales this year")
    pg.click("button[type=submit]")
    pg.wait_for_selector(".headline")
    pg.wait_for_timeout(500)
    pg.check("[data-both]")
    shot("01-ask-sales-both")
    # hero 1: TM brief marathi
    pg.goto(base + "?as=U042&tab=brief")
    pg.wait_for_selector("#dsel")
    pg.select_option("#lsel", "mr")
    pg.wait_for_selector("#copy")
    pg.wait_for_timeout(500)
    shot("02-brief-D1100-marathi")
    # hero 2: RSM pack
    pg.goto(base + "?as=U005&tab=pack")
    pg.wait_for_selector(".list")
    shot("03-monday-pack-br-south")
    # bridge
    pg.goto(base + "?as=U002&tab=bridge")
    pg.wait_for_selector("svg")
    shot("04-bridge-india-q2")
    # health
    pg.goto(base + "?as=U002&tab=health")
    pg.wait_for_selector("table")
    shot("05-data-health")
    # guardrail
    pg.goto(base + "?as=U022")
    pg.wait_for_timeout(500)
    pg.fill("#q", "What were sales in BR-S02?")
    pg.click("button[type=submit]")
    pg.wait_for_selector(".refuse")
    shot("06-refusal")
    # mobile 360 dark
    pg.emulate_media(color_scheme="dark")
    pg.goto(base + "?as=U042&tab=brief")
    pg.wait_for_selector("#copy")
    shot("07-brief-mobile-dark", 360, 800)
    pg.goto(base + "?as=U005&tab=pack")
    pg.wait_for_selector(".list")
    shot("08-pack-mobile-dark", 360, 800)
    pg.goto(base + "?as=U002")
    pg.wait_for_timeout(500)
    pg.fill("#q", "return rate in BR-South FY26")
    pg.click("button[type=submit]")
    pg.wait_for_selector(".headline")
    shot("09-ask-returns-mobile-dark", 360, 800)
    ov = pg.evaluate("document.documentElement.scrollWidth")
    print("scrollWidth at 360:", ov, "errors:", errs)
    b.close()
