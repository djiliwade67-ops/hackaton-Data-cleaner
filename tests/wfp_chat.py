"""Vérification de la réponse du chat contre le CSV original."""
import csv
import os
import sys
from collections import Counter
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from run_frontend import lancer

if len(sys.argv)==1:
    lancer([sys.executable,__file__,"run"])
else:
    source=Path("data/wfp_food_prices_sen.csv")
    with source.open(encoding="utf-8-sig") as f:
        reference=Counter(row["admin1"] for row in csv.DictReader(f))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        page=browser.new_page(viewport={"width":1366,"height":1070})
        page.goto(os.environ["DATACOACH_URL"])
        page.locator("#file-input").set_input_files(source)
        page.locator("#home-send").click()
        expect(page.locator("#back-chat")).to_be_visible(timeout=60000)
        page.locator("#close-drawer").click()
        fab=page.locator("#open-drawer")
        initial=fab.bounding_box()
        if os.getenv("DC_PREVIEW"):
            page.screenshot(path=str(Path(os.environ["DC_PREVIEW"])/"bouton-chat.png"))
        grille=page.locator("#metrics")
        largeur=grille.bounding_box()["width"]
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        assert page.evaluate("window.scrollY")>0
        assert fab.bounding_box()==initial
        fab.click()
        champ=page.locator("#drawer-input")
        expect(champ).to_be_focused()
        champ.press("Shift+Enter")
        expect(champ).to_have_value("\n")
        assert grille.bounding_box()["width"]==largeur
        position=page.locator("#drawer").bounding_box()
        page.evaluate("window.scrollTo(0,0)")
        assert page.locator("#drawer").bounding_box()==position
        def demander(q):
            champ.fill(q)
            with page.expect_response("**/api/chat",timeout=30000) as attente:
                champ.press("Enter")
            expect(champ).to_have_value("")
            expect(page.locator("#drawer-send")).to_be_enabled()
            return attente.value.json()
        demander("Quel est le nombre de releves par region")
        expect(page.locator("#drawer-thread tbody tr")).to_have_count(len(reference))
        demander("quel est leur poucentage")
        expect(page.locator("#drawer-thread table").last.locator("tbody tr")).to_have_count(len(reference))
        rep=demander("Et le graphique ?")
        assert rep["charts"][0]["unit"]=="%"
        for x in rep["charts"][0]["values"]:
            assert abs(x["value"]-100*reference[x["label"]]/sum(reference.values()))<1e-8
        demander("envoie le diagramme pour le nombre de releves par region")
        chart=page.locator("#drawer-thread .live-chat-charts").last
        rows=chart.locator(".live-bar-row")
        expect(rows).to_have_count(len(reference))
        for row in rows.all():
            nom=row.locator("span").inner_text()
            assert int("".join(row.locator("strong").inner_text().split()))==reference[nom]
        if os.getenv("DC_PREVIEW"):
            chart.screenshot(path=str(Path(os.environ["DC_PREVIEW"])/"wfp-regions.png"))
            page.screenshot(path=str(Path(os.environ["DC_PREVIEW"])/"chat-flottant.png"))
        prix=demander("Vérifiez les tarifs récents sur les mêmes marchés avant de réviser un budget. Comparez toujours le même produit dans la même unité.")
        assert prix["charts"][0]["unit"]=="XOF/KG"
        suite=demander("Generes en un diagramme")
        assert suite["charts"]==prix["charts"]
        cat=demander("par categorie")
        assert cat["clarification"]["kind"]=="operation"
        with page.expect_response("**/api/chat") as calcul:
            page.locator("#drawer-thread .dc-choice").filter(has_text="Nombre de lignes").click()
        assert len(calcul.value.json()["charts"][0]["values"])==4
        expect(page.locator("#drawer-send")).to_be_enabled()
        presence=demander("Les mêmes marchés répondent-ils chaque mois ?")
        assert len(presence["charts"][0]["values"])==12
        print(prix["answer"],presence["answer"])
        cercle=demander("envoie le diagramme circulaire du nombre de releves par region")
        assert cercle["charts"][0]["type"]=="donut"
        assert {v["label"]:v["value"] for v in cercle["charts"][0]["values"]}==dict(reference)
        expect(page.locator("#drawer-thread .v4-donut-legend>div")).to_have_count(len(reference))
        rep=demander("Nombre de relevés par groupe")
        options=page.locator("#drawer-thread .dc-choice")
        expect(options).to_have_count(len(rep["clarification"]["options"]))
        if os.getenv("DC_PREVIEW"):
            page.locator("#drawer").screenshot(path=str(Path(os.environ["DC_PREVIEW"])/"choix.png"))
        options.filter(has_text="admin1").click()
        expect(options).to_have_count(0)
        expect(page.locator("#drawer-send")).to_be_enabled()
        assert len(demander("Et le graphique ?")["charts"][0]["values"])==len(reference)
        champ.press("Escape")
        expect(fab).to_be_visible()
        page.locator("#back-chat").click()
        page.set_viewport_size({"width":390,"height":844})
        home=page.locator("#home-input")
        home.fill("Nombre de lignes par groupe")
        home.press("Enter")
        grid=page.locator("#full-thread .dc-choices")
        expect(grid).to_be_visible()
        assert grid.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        grid.locator("button").filter(has_text="admin1").click()
        expect(grid).to_have_count(0)
        expect(page.locator("#full-thread table").last.locator("tbody tr")).to_have_count(len(reference))
        print(len(reference),sum(reference.values()))
        browser.close()
