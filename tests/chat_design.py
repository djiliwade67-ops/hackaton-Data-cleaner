"""Contrôle des messages riches, sans appel à un modèle externe."""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from run_frontend import lancer


def verifier(browser,width):
    page=browser.new_page(viewport={"width":width,"height":910})
    erreurs=[]
    page.on("pageerror",lambda e:erreurs.append(str(e)))
    page.goto(os.environ["DATACOACH_URL"])
    page.locator("#home-input").fill("Fais le point sur mes commandes.")
    page.locator("#file-input").set_input_files("data/05_commandes.csv")
    expect(page.locator("#dashboard-screen")).to_be_visible()
    page.locator("#open-drawer").click()
    page.locator("#expand-drawer").click()
    expect(page.locator("#full-thread .dc-chat-file")).to_be_visible()
    expect(page.locator("#full-thread .dc-advice")).to_be_visible()
    def capture(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        if os.getenv("DC_PREVIEW"):
            page.screenshot(path=str(Path(os.environ["DC_PREVIEW"])/f"chat-{name}-{width}.png"))
    capture("import")
    page.locator("#home-input").fill("Combien de lignes ?")
    page.locator("#home-input").press("Enter")
    expect(page.locator("#full-thread .dc-trace")).to_be_visible()
    page.route("**/api/chat",lambda route:route.fulfill(json={"mode":"ia","answer":
        "**Suivi des commandes**\n\nVoici les points à vérifier.\n\n| Statut | Priorité |\n|---|---|\n| En cours | Vérifier le délai |\n| Livrée | Confirmer la réception |\n\n**Conseil** : vérifiez les échéances avant toute relance."}))
    page.locator("#home-input").fill("Comment organiser le suivi ?")
    page.locator("#home-send").click()
    expect(page.locator("#full-thread table tbody tr")).to_have_count(2)
    expect(page.locator("#full-thread .bot").last).not_to_contain_text("**")
    capture("table")
    page.locator("#theme").click()
    capture("dark")
    page.locator("#open-dashboard").click()
    expect(page.locator("#drawer")).to_be_visible()
    expect(page.locator("#drawer-thread table")).to_be_visible()
    capture("drawer")
    assert not erreurs,erreurs
    page.close()


if __name__=="__main__":
    if len(sys.argv)==1:
        lancer([sys.executable,__file__,"run"])
    else:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
            for width in (1366,390):
                verifier(browser,width)
            browser.close()
