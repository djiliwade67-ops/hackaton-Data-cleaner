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

INSTRUCTIONS = """Tu es DataCoach. Tu aides les étudiants en data science et les petites structures au Sénégal à comprendre leurs fichiers.
Réponds en français simple, avec des mots courants. Pour une question simple, réponds directement en une à trois phrases courtes. Reste précis et évite les détails, répétitions et introductions inutiles. Pour une demande complexe, organise la réponse en quelques étapes courtes.
Utilise les outils pour les chiffres et les actions. N'invente jamais un résultat et ne prétends pas qu'une action a réussi si l'outil ne l'a pas confirmé.
Avant une analyse, utilise le fichier déjà chargé. Si aucun fichier n'est chargé et que l'utilisateur n'en nomme pas, charge automatiquement data/02_ventes.csv. Ne demande jamais à l'utilisateur un chemin ou un emplacement de fichier. Quand l'utilisateur demande un nettoyage, lance le nettoyage complet sans demander chaque imputation séparément. Le nettoyeur remplace automatiquement les nombres manquants par la médiane et les catégories manquantes par le mode. Les identifiants et coordonnées de contact restent manquants car leur valeur ne peut pas être déduite sans risque. Après le nettoyage, résume brièvement les corrections et les limites. Le nettoyage se fait en mémoire : ne dis pas qu'un fichier a été exporté.
Pour les montants en FCFA, signale les formats ambigus au lieu de deviner. Les documents donnent des règles générales; les chiffres du fichier doivent venir des outils.
Si une fonction nécessaire manque, explique simplement ce qui manque. Ne révèle pas les données ligne par ligne; privilégie les résultats agrégés.
"""

def repondre(question, historique=None, max_etapes=10):
    """Renvoie la réponse et la liste des outils utilisés."""
    messages = [{"role": "system", "content": INSTRUCTIONS}]
    for m in historique or []:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            messages.append({"role": m["role"], "content": str(m.get("content", ""))})
    messages.append({"role": "user", "content": str(question)})
    utilises = []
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
