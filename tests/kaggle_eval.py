"""Évaluation hors ligne. Lancer depuis la racine après téléchargement des archives CC0."""
import csv
import hashlib
import io
import math
import os
from pathlib import Path
import re
import statistics
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(FOURNISSEUR="local", GROQ_API_KEY="", PYTHON_DOTENV_DISABLED="1")
from fastapi.testclient import TestClient
from server import app
import agent

DATA = ROOT / "tests/kaggle-data"
SETS = [
    ("uciml/iris", 2, "Iris.csv", "utf-8-sig", [
        ("Quelle est la moyenne de SepalLengthCm ?", "SepalLengthCm", statistics.mean, None),
        ("Quelle est la longueur moyenne des sépales en cm ?", "SepalLengthCm", statistics.mean, None),
        ("Quelle est la médiane de PetalWidthCm ?", "PetalWidthCm", statistics.median, None),
        ("Quel est le maximum de PetalLengthCm pour Iris-setosa ?", "PetalLengthCm", max, ("Species","Iris-setosa")),
        ("Combien de lignes pour Iris-virginica ?", None, len, ("Species","Iris-virginica")),
    ]),
    ("kyanyoga/sample-sales-data", 1, "sales_data_sample.csv", "cp1252", [
        ("Quelle est la somme de SALES ?", "SALES", math.fsum, None),
        ("Quel est le total des ventes ?", "SALES", math.fsum, None),
        ("Quelle est la moyenne de PRICEEACH ?", "PRICEEACH", statistics.mean, None),
        ("Quelle est la somme de SALES pour France ?", "SALES", math.fsum, ("COUNTRY","France")),
        ("Combien de lignes pour Paris ?", None, len, ("CITY","Paris")),
        ("Combien de lignes pour la ville de VilleInexistante ?", None, len, ("CITY","VilleInexistante")),
    ]),
    ("shivamb/netflix-shows", 5, "netflix_titles.csv", "utf-8-sig", [
        ("Combien de lignes pour Movie ?", None, len, ("type","Movie")),
        ("Combien de lignes pour TV Show ?", None, len, ("type","TV Show")),
        ("Combien de lignes pour les films ?", None, len, ("type","Movie")),
        ("Quelle est la médiane de release_year ?", "release_year", statistics.median, None),
        ("Quelle est la plus ancienne année de sortie ?", "release_year", min, None),
    ]),
]


def numeric_answer(answer, unit=''):
    # Lire uniquement la ligne du résultat et jamais les chiffres de la source.
    parts = answer.split("\n\n")
    if len(parts) < 2:
        return None
    suffix = " "+re.escape(unit) if unit else ""
    match = re.fullmatch(r"([-+\d., eE]+)" + suffix + r" \(\d+ observation\(s\) dans ce groupe\)", parts[1])
    if match:
        return float(match[1].replace(" ", "").replace(",", "."))


def evaluate(client, slug, version, filename, encoding, questions):
    with ZipFile(DATA / (slug.split("/")[0]+".zip")) as archive:
        raw = archive.read(filename)
    rows = list(csv.DictReader(io.StringIO(raw.decode(encoding),newline="")))
    started = perf_counter()
    response = client.post("/api/import",files={"fichier":(filename,raw,"text/csv")})
    elapsed = perf_counter()-started
    lines = [f"## [{slug}](https://www.kaggle.com/datasets/{slug}/versions/{version})",
             "", f"CC0 · {filename} · {len(rows)} lignes · import en {elapsed:.2f} s",
             "", "Empreinte SHA-256 du CSV `"+hashlib.sha256(raw).hexdigest()+"`", ""]
    if not response.is_success:
        return lines+[f"Import impossible (HTTP {response.status_code})."], [], False
    sid = response.json()["session"]
    report = response.json()["report"]
    checks = []
    try:
        exported = client.get("/api/export",params={"session_id":sid})
        out = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig")),delimiter=";"))
        ok = (report["source_rows"]==len(rows) and report["rows"]==len(out)
              and bool(report["brief"]) and bool(report["diagnostic"]))
        if filename == "netflix_titles.csv":
            from datetime import datetime
            valid = 0
            for row in rows:
                try:
                    datetime.strptime(row["date_added"].strip(), "%B %d, %Y")
                    valid += 1
                except ValueError:
                    pass
            recognized = next((x["available"] for x in report["diagnostic"]["coverage"]
                               if x["column"]=="date_added"), None)
            lines += [f"Dates d’ajout lisibles indépendamment — {valid}. Reconnues par DataCoach — {recognized}. "
                      "Le CSV utilise des noms de mois anglais. Les questions sur release_year sont vérifiées séparément.", ""]
        if filename == "sales_data_sample.csv":
            orders = len({x["ORDERNUMBER"] for x in rows})
            lines += [f"Le fichier distingue {orders} commandes pour {len(rows)} lignes. "
                      "ORDERNUMBER est un identifiant. Les commandes peuvent comporter plusieurs articles.", ""]
        lines += ["**Première question du rapport** — "+report["brief"][0]["question"],
                  "",report["brief"][0]["fact"],""]
        lines += [f"Secteur proposé — {report['sector_label']}. {report['rows']} lignes analysées et {len(out)} exportées.",
                  "", f"Contrôles signalés — {len(report['quality'])}. " + ", ".join(
                  x["column"]+" "+str(x["available"])+"/"+str(x["total"]) for x in report["diagnostic"]["coverage"]),
                  "", "| Question | Référence CSV | Résultat lu | Verdict |",
                  "|---|---:|---:|---|"]
        for question, key, op, filt in [("Combien de lignes ?", None, len, None)]+questions:
            subset = [r for r in rows if not filt or r[filt[0]]==filt[1]]
            expected = op([float(r[key]) for r in subset]) if key else len(subset)
            res = client.post("/api/chat",json={"session_id":sid,"message":question})
            body = res.json() if res.is_success else {}
            answer = body.get("answer","")
            unit = "cm" if key and key.endswith("Cm") else ""
            value = numeric_answer(answer, unit)
            if value is not None:
                result = "Correct" if math.isclose(value,expected,rel_tol=1e-8) else "Incorrect"
            else:
                result = "Sans calcul" if not body.get("tools") else "À vérifier"
                if not res.is_success:
                    result = f"HTTP {res.status_code}"
                print(slug,question,result,answer[:130])
            checks.append(result)
            lines.append(f"| {question} | {expected:.10g} | {value if value is not None else '—'} | {result} |")
        return lines,checks,ok
    finally:
        client.delete("/api/fichier",params={"session_id":sid})


if __name__=="__main__":
    assert not agent.pret()
    with TestClient(app,raise_server_exceptions=False) as client:
        runs = [evaluate(client,*spec) for spec in SETS]
    checks = [item for _,items,_ in runs for item in items]
    total = sum(1+len(spec[-1]) for spec in SETS)
    stats = (f"{sum(ok for _,_,ok in runs)}/{len(runs)} parcours import, rapport et export cohérents en nombre de lignes. "
             f"{checks.count('Correct')}/{total} réponses chiffrées correctes, "
             f"{checks.count('Incorrect')} incorrectes, {checks.count('Sans calcul')} sans calcul, "
             f"{total-checks.count('Correct')-checks.count('Incorrect')-checks.count('Sans calcul')} autres cas.")
    lines = ["# DataCoach · Essai sur Kaggle", "", stats, "",
             "Mode local, sans fournisseur distant. Chaque question démarre sans historique. "
             "Les références sont calculées séparément avec le module CSV de Python sur les fichiers originaux. "
             "Le contrôle vérifie aussi la présence de cm pour les longueurs et largeurs. Il porte sur les réponses numériques simples, pas sur la pertinence des recommandations. "
             "Une réponse sans calcul peut être une demande de précision légitime.", "",
             "Pour reproduire le test, placer chaque archive dans `tests/kaggle-data/<auteur>.zip` puis exécuter `python tests/kaggle_eval.py`.", ""]
    for section,_,_ in runs:
        lines.extend(section+[""])
    (ROOT/"KAGGLE_TESTS.md").write_text("\n".join(lines),encoding="utf-8")
    print(stats)
