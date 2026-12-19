"""Rendu et impression du rapport, sur ordinateur et téléphone."""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from run_frontend import lancer


def check(browser, path, width):
    page = browser.new_page(viewport={"width":width,"height":1000})
    errors = []
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.goto(os.environ["DATACOACH_URL"])
    page.locator("#file-input").set_input_files(str(path))
    page.locator("#home-send").click()
    expect(page.locator("#dashboard-screen")).to_be_visible(timeout=60000)
    for tab, section in [("quality","#quality-kpis"),("report",".brief-question")]:
        page.locator(f".v3-tabs [data-tab='{tab}']").click()
        expect(page.locator(section).first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), (tab,path,width)
        if os.environ.get("DC_PREVIEW"):
            page.screenshot(path=f"{os.environ['DC_PREVIEW']}/{path.stem}-{tab}-{width}.png")
    assert page.locator(".brief-rule").count() == page.locator(".brief-question").count()
    expect(page.locator("#report-actions")).to_contain_text("Faits vérifiés")
    page.emulate_media(media="print")
    assert page.locator(".brief-rule").first.is_visible()
    pdf = page.pdf(format="A4",print_background=True)
    if os.environ.get("DC_PREVIEW"):
        (Path(os.environ["DC_PREVIEW"])/f"{path.stem}-rapport.pdf").write_bytes(pdf)
    assert pdf.startswith(b"%PDF") and len(pdf)>5000
    assert not errors,errors
    print(path,width,len(pdf))
    page.close()


if __name__=="__main__":
    if len(sys.argv)==1:
        lancer([sys.executable,__file__,"run"])
    else:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
            check(browser,Path("data/02_ventes.csv"),1366)
            check(browser,Path("tests/fixtures/agriculture.csv"),390)
            if Path("data/wfp_food_prices_sen.csv").exists():
                check(browser,Path("data/wfp_food_prices_sen.csv"),1366)
            browser.close()
