"""Vérifie les trois schémas Kaggle à travers le navigateur, en mode local."""
import os
import sys
from pathlib import Path
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect
from run_frontend import lancer


def verifier(browser, auteur, fichier, secteur, texte, largeur):
    page = browser.new_page(viewport={"width":largeur,"height":900})
    erreurs = []
    page.on("pageerror",lambda err: erreurs.append(str(err)))
    page.goto(os.environ["DATACOACH_URL"])
    with ZipFile(Path("tests/kaggle-data") / (auteur+".zip")) as z:
        page.locator("#file-input").set_input_files({
            "name":"source.csv","mimeType":"text/csv","buffer":z.read(fichier)})
    page.locator("#home-send").click()
    expect(page.locator("#dash-title")).to_contain_text(secteur,timeout=60000)
    expect(page.locator("#metrics")).to_be_visible()
    for tab in ("overview","quality","report"):
        page.locator(f".v3-tabs [data-tab='{tab}']").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"),tab
    expect(page.locator("#report-document")).to_contain_text(texte)
    assert not erreurs,erreurs
    page.close()
    print(secteur,largeur,"OK")


if __name__=="__main__":
    if len(sys.argv)==1:
        lancer([sys.executable,__file__,"run"])
    else:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
            verifier(browser,"uciml","Iris.csv","Botanique","espèces",390)
            verifier(browser,"kyanyoga","sales_data_sample.csv","Commerce","annulées",1366)
            verifier(browser,"shivamb","netflix_titles.csv","Audiovisuel","1925",1366)
            browser.close()
