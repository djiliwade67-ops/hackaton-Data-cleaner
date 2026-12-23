"""Test navigateur optionnel sur ordinateur et mobile.

Installer Playwright séparément (dépendance de test, pas de DataCoach).
Ce script est lancé par run_frontend.py --browser.
"""
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ORIGINE = os.environ["DATACOACH_URL"]
SOURCE = Path(__file__).resolve().parents[1]/"data/02_ventes.csv"

def parcours(browser, largeur, hauteur):
    page = browser.new_page(viewport={"width":largeur,"height":hauteur})
    erreurs = []
    page.on("pageerror",lambda exc: erreurs.append(str(exc)))
    page.on("dialog",lambda dialog:dialog.accept())
    page.goto(ORIGINE)
    expect(page.locator("#welcome")).to_be_visible()
    page.locator("#home-input").fill("Comparer les ventes")
    page.locator("#file-input").set_input_files(str(SOURCE))
    expect(page.locator("#dashboard-screen")).to_be_visible()
    expect(page.locator("#metrics")).to_contain_text("167")
    expect(page.locator("#drawer")).to_be_visible()
    page.locator("#close-drawer").click()
    page.locator("#hero-highlight .v4-score").click()
    expect(page.locator("#kpi-sheet")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#metrics")).to_contain_text("Total des ventes renseignées")
    expect(page.locator("#metrics")).to_contain_text("Part du premier produit en montant")
    page.locator('[data-scenario="without"]').click()
    expect(page.locator("#metrics")).to_contain_text("137")
    expect(page.locator("#home-send")).to_be_enabled()
    page.locator("#open-drawer").click()
    expect(page.locator("#drawer")).to_be_visible()
    page.locator("#drawer-input").fill("Quels risques de concentration ?")
    page.locator("#drawer-send").click()
    expect(page.locator("#drawer-thread")).to_contain_text(re.compile("produits|catégories"))
    page.locator("#expand-drawer").click()
    expect(page.locator("#full-thread")).to_contain_text("risques de concentration")
    page.locator("#open-dashboard").click()
    page.locator(".v3-tabs [data-tab='quality']").click()
    expect(page.locator("#mapping-list select").first).to_be_visible()
    with page.expect_download() as download:
        page.locator("#export-clean").click()
    assert download.value.suggested_filename.endswith(".csv")
    page.locator(".v3-tabs [data-tab='report']").click()
    expect(page.locator("#report-document")).to_be_visible()
    expect(page.locator("#report-title")).not_to_be_empty()
    assert page.locator("#report-document").evaluate(
        "el => getComputedStyle(el).backgroundColor !== 'rgba(0, 0, 0, 0)'")
    expect(page.locator("#report-summary")).not_to_be_empty()
    expect(page.locator("#report-metrics")).to_contain_text("137")
    page.locator("#dashboard-theme").click()
    expect(page.locator("#dc-v3")).to_have_attribute("data-theme","dark")
    assert not erreurs, erreurs
    # Le document racine doit rester dans la largeur de l'écran.
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
    # Ajouter un second fichier depuis le tableau de bord, puis restaurer le scénario.
    page.locator("#source-menu > summary").click()
    with page.expect_file_chooser() as choix:
        page.locator("#add-source").click()
    choix.value.set_files({"name":"villes.csv","mimeType":"text/csv","buffer":b"ville,quantite\nParis,5\nLyon,9\n"})
    expect(page.locator("#dashboard-screen")).to_be_visible()
    page.locator("#open-drawer").click()
    page.locator("#drawer-input").fill("Combien de lignes ?")
    page.locator("#drawer-send").click()
    expect(page.locator("#drawer-thread")).to_contain_text("2 observation(s)")
    expect(page.locator("#active-source option")).to_have_count(2)
    page.locator("#close-drawer").click()
    page.locator("#source-menu > summary").click()
    page.locator("#active-source").select_option("1")
    expect(page.locator("#scenario")).to_have_value("without")
    expect(page.locator("#metrics")).to_contain_text("137")
    page.locator("#compare-files").click()
    expect(page.locator("#full-thread")).to_contain_text("Chaque fichier garde")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
    page.locator("#new-top").click()
    expect(page.locator("#welcome")).to_be_visible()
    page.close()

if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
        parcours(browser,1366,768)
        parcours(browser,390,844)
        browser.close()
    print("Parcours navigateur ordinateur et mobile : OK.")
