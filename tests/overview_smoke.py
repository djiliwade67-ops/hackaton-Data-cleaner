"""Contrôle des vues de synthèse sur des fichiers de structures différentes."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from run_frontend import lancer

def verifier(browser, source, width, dark):
    page = browser.new_page(viewport={"width":width,"height":980})
    errors = []
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.goto(os.environ["DATACOACH_URL"])
    if dark:
        page.locator("#theme").click()
    page.locator("#file-input").set_input_files(str(source))
    page.locator("#home-send").click()
    expect(page.locator("#dashboard-screen")).to_be_visible(timeout=45000)
    panels = page.locator("#hero-chart .dc-panel, #charts .dc-panel")
    assert 1 <= panels.count() <= 5
    assert 1 <= page.locator("#metrics article").count() <= 4
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), source
    if os.getenv("DC_PREVIEW"):
        page.screenshot(path=f"{os.environ['DC_PREVIEW']}/{source.stem}-{width}.png")
    for panel in panels.all():
        switch = panel.locator(".dc-switch")
        if switch.is_visible():
            switch.click()
            expect(panel.locator(".dc-table")).to_be_visible()
            switch.click()
        select = panel.locator("select")
        if select.is_visible():
            for i in range(select.locator("option:enabled").count()):
                select.select_option(index=i)
                assert panel.locator(".dc-plot > *").count()
    assert not errors,errors
    print(source,width,"OK")
    page.close()

if __name__ == "__main__":
    import sys
    if len(sys.argv)==1:
        lancer([sys.executable,__file__,"run"])
    else:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
            for i,path in enumerate(sorted(Path("data").glob("0*.csv"))+sorted(Path("tests/fixtures").glob("*.csv"))):
                verifier(browser,path,1366,i in (2,6))
            verifier(browser,Path("data/02_ventes.csv"),390,False)
            browser.close()
