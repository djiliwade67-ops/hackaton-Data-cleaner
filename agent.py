"""Boucle de conversation de DataCoach."""
import json
import os
from dotenv import load_dotenv
from openai import OpenAI
import outils

load_dotenv()
FOURNISSEUR = os.getenv("FOURNISSEUR", "groq").strip().lower()
MODELE = os.getenv("MODELE", "openai/gpt-oss-20b").strip()
if FOURNISSEUR == "ollama":
    MODELE = os.getenv("MODELE", "qwen2.5:3b").strip()
    client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
else:
    client = OpenAI(base_url="https://api.groq.com/openai/v1",
                    api_key=os.getenv("GROQ_API_KEY") or "cle-absente")

INSTRUCTIONS = """Tu es DataCoach, assistant d'analyse de données pour étudiants et petites structures au Sénégal.
Réponds en français simple. Pour une question simple, réponds en une à trois phrases. Pour une analyse, ne recopie pas seulement des chiffres : explique deux ou trois constats utiles et ce qu'ils signifient.
Format d'une analyse : 1) En bref, 2) KPI clés avec unités, 3) Constats dérivés, 4) Limites ou valeurs exclues, 5) une ou deux questions de relance pertinentes. Reste court; n'affiche pas tous les indicateurs si seuls quelques-uns répondent à la question.
Le modèle n'effectue aucun calcul. Utilise les outils Python et explique les résultats sans inventer. Présente les indicateurs en chiffres lisibles, FCFA pour les montants, pourcentage pour les parts/variations, et effectif pour leur base.
Pour une demande de bilan, résumé, diagnostic ou KPI, utilise le rapport complet afin d'obtenir les KPI métier et les constats. Pour un calcul groupé, temporel, filtré, classement ou comparaison, utilise les noms de colonnes exacts du diagnostic et les outils spécialisés. Compose les outils nécessaires; n'appelle pas tous les outils à chaque question. Par exemple, diagnostic puis comparer_periodes pour comparer deux périodes par produit, ou diagnostic puis filtrer_agreger et classer_donnees pour un top après filtre.
Si un diagnostic du jeu courant est déjà fourni dans le contexte de cette demande, réutilise-le sans le redemander. Ne dis jamais qu'un calcul est impossible avant d'avoir essayé l'outil pertinent.
Distingue les anomalies détectées des corrections réellement faites. Les montants manquants ou ambigus sont exclus, et leur nombre doit être signalé. N'interprète pas un pourcentage lorsque la base de comparaison est zéro.
Le nettoyage impute automatiquement les nombres manquants par médiane et les catégories par mode. Les identifiants et coordonnées personnelles restent vides pour ne pas inventer de données. Le nettoyage est en mémoire et ne modifie pas l'original.
N'expose jamais de lignes source ni de données personnelles; retourne seulement des agrégats. Après chaque réponse liée aux données, termine par une ou deux questions de relance courtes, précises et réalisables avec les outils disponibles; varie-les selon les résultats. Pour les sujets hors dataset, réponds simplement puis propose une relance utile si un jeu est chargé.
"""

def repondre(question, historique=None, max_etapes=10):
    """Renvoie la réponse et la liste des outils utilisés."""
    messages = [{"role": "system", "content": INSTRUCTIONS}]
    for m in historique or []:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            messages.append({"role": m["role"], "content": str(m.get("content", ""))})
    messages.append({"role": "user", "content": str(question)})
    utilises = []
    q=str(question).lower()
    declencheurs=("analyse","résumé","resume","statistique","diagnostic","kpi","bilan",
                  "performance","par mois","par produit","par région","par region",
                  "compare","comparer","évolution","evolution","top ","classement",
                  "filtre","progression","part de")
    if any(mot in q for mot in declencheurs):
        complet=any(mot in q for mot in ("analyse globale","résumé","resume","statistique","diagnostic","kpi","bilan","performance"))
        contexte=outils.diagnostic_donnees(complet=complet)
        messages.insert(1,{"role":"system","content":
            "Résultat du diagnostic du jeu actuellement chargé; réutilise ces colonnes exactes et ces KPI, ne le redemande pas :\n"+str(contexte)[:5800]})
        utilises.append("diagnostic_donnees")
    if FOURNISSEUR != "ollama" and not os.getenv("GROQ_API_KEY"):
        return "La clé GROQ_API_KEY n'est pas configurée dans .env.", utilises
    for _ in range(max(1, int(max_etapes))):
        try:
            resultat = client.chat.completions.create(
                model=MODELE, messages=messages, tools=outils.DESCRIPTIONS,
                tool_choice="auto")
        except Exception as erreur:
            return f"Le modèle ne répond pas ({type(erreur).__name__}). Vérifie la connexion, la clé et le modèle.", utilises
        msg = resultat.choices[0].message
        appels = msg.tool_calls or []
        if not appels:
            return msg.content or "Je n'ai pas reçu de réponse exploitable.", utilises
        messages.append({
            "role": "assistant", "content": msg.content or "",
            "tool_calls": [{"id": a.id, "type": "function",
                            "function": {"name": a.function.name, "arguments": a.function.arguments or "{}"}}
                           for a in appels]})
        for appel in appels:
            nom = appel.function.name
            try:
                args = json.loads(appel.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("Paramètres invalides")
                contenu = outils.executer(nom, args)
            except Exception as erreur:
                contenu = f"Outil indisponible ({type(erreur).__name__}); vérifie ses paramètres."
            utilises.append(nom)
            messages.append({"role": "tool", "tool_call_id": appel.id,
                             "content": str(contenu)[:6000]})
    return "J'ai atteint la limite d'étapes. Précise le fichier ou la question.", utilises

if __name__ == "__main__":
    print(f"DataCoach prêt ({FOURNISSEUR} · {MODELE}). Tapez « quitter » pour sortir.")
    historique = []
    while True:
        question = input("\nVous : ").strip()
        if question.lower() in ("quitter", "exit", ""):
            break
        reponse, appels = repondre(question, historique)
        print(f"DataCoach : {reponse}")
        if appels:
            print("Outils : " + ", ".join(appels))
        historique.extend([{"role": "user", "content": question},
                           {"role": "assistant", "content": reponse}])
