"""
L'interface web de l'agent (Gradio) : python app.py, puis ouvrez le lien affiché.
Dans Google Colab, un lien public « gradio.live » est créé pour la démo.
"""
import gradio as gr

from agent import FOURNISSEUR, MODELE, repondre


def texte(contenu):
    """Gradio donne le texte tel quel, ou en morceaux selon la version : on récupère le texte."""
    if isinstance(contenu, str):
        return contenu
    if isinstance(contenu, list):
        return " ".join(texte(c) for c in contenu)
    if isinstance(contenu, dict):
        return contenu.get("text", "")
    return str(contenu)


def discuter(message, historique):
    hist = [{"role": m["role"], "content": texte(m["content"])} for m in historique if m.get("role") in ("user", "assistant")]
    message = texte(message)
    rep, utilises = repondre(message, hist)
    return rep + (f"\n\n_🔧 Outils utilisés : {', '.join(utilises)}_" if utilises else "")


demo = gr.ChatInterface(
    discuter,
    title="🤖 Mon agent IA · Hackathon ISI 2026",
    description=f"Modèle : {MODELE} ({FOURNISSEUR}). Remplacez ce titre et cette description par votre projet.",
    examples=["Quelle heure est-il à Dakar ?", "C'est quoi le Sénégal ?", "Que dit le règlement sur les équipes ?"],
)

if __name__ == "__main__":
    import sys
    demo.launch(share="google.colab" in sys.modules)
