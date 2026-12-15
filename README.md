# 🤖 Agent de départ · Hackathon Agents IA ISI 2026

Un petit agent IA **qui marche tout de suite**, à transformer en VOTRE projet.
Il répond en français, sait lire l'heure à Dakar, chercher sur Wikipédia et fouiller dans vos documents.
Organisé par Tech Galsen et l'AMEA, avec Empire du Web.

> Un agent IA = un **modèle** (le cerveau) + des **instructions** (son rôle) + des **outils** (ce qu'il sait faire) + une **mémoire** (la conversation).

## 1. Le lancer en 10 minutes

### Option A · Google Colab (rien à installer, conseillé pour débuter)
1. Ouvrez `demarrage.ipynb` dans Google Colab (Fichier › Importer un notebook).
2. Créez une clé gratuite sur **https://console.groq.com/keys**.
3. Dans Colab : icône 🔑 (Secrets) à gauche › ajoutez `GROQ_API_KEY` avec votre clé.
4. Exécutez les cellules une par une. Un lien `gradio.live` s'affiche : c'est votre démo.

### Option B · Sur votre ordinateur
```bash
python -m venv .venv
# Windows : .venv\Scripts\activate     Mac/Linux : source .venv/bin/activate
pip install -r requirements.txt
copy .env.exemple .env        # Mac/Linux : cp .env.exemple .env   puis mettez votre clé dans .env
python agent.py               # test dans le terminal
python app.py                 # interface web : ouvrez http://127.0.0.1:7860
```

### Option C · Sans internet (Ollama)
Installez **https://ollama.com**, puis `ollama pull qwen2.5:3b` et dans `.env` :
`FOURNISSEUR=ollama` et `MODELE=qwen2.5:3b`. Plus lent, mais gratuit et hors ligne.

## 2. Le transformer en VOTRE agent
| Fichier | Ce que vous changez |
|---|---|
| `agent.py` | `INSTRUCTIONS` : le rôle de votre agent (qui il aide, comment il parle, ce qu'il ne doit jamais faire) |
| `outils.py` | Vos outils : une fonction Python + sa description + son nom dans `FONCTIONS` |
| `documents/` | Vos documents (.md, .txt) : cours, FAQ, procédures, fiches |
| `app.py` | Le titre, la description et les exemples de l'interface |

## 3. Les 4 règles d'or
1. **Jamais de clé d'API dans le code** ni sur GitHub : elle reste dans `.env` (déjà ignoré par `.gitignore`).
2. **Vérifiez ce que dit le modèle** : il peut inventer (titres de livres, chiffres, lois). Faites-le s'appuyer sur vos outils et documents.
3. **Pas de données personnelles réelles** sans autorisation : utilisez des exemples fictifs.
4. **Chaque membre doit pouvoir expliquer chaque partie du code** devant le jury.

## 4. Aide
Discord du hackathon › **#questions-hackathon**. Le staff conseille, il ne code pas à votre place.
