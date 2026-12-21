"""Lancer DataCoach sur l'ordinateur local : python app.py."""
import os
import socket
import threading
import webbrowser
import httpx
import uvicorn
from server import app


def serveur_existant(port):
    """Identifie un serveur déjà ouvert sur le port local."""
    try:
        with socket.create_connection(("127.0.0.1",port),timeout=1):
            pass
    except OSError:
        return None
    try:
        reponse=httpx.get(f"http://127.0.0.1:{port}/openapi.json",timeout=2,trust_env=False)
        if reponse.is_success and reponse.json().get("info",{}).get("title")=="DataCoach":
            return "datacoach"
    except (httpx.HTTPError,ValueError):
        pass
    return "autre"


if __name__ == "__main__":
    port=int(os.getenv("PORT","8000"))
    adresse=f"http://127.0.0.1:{port}"
    ouvrir=os.getenv("OUVRIR_NAVIGATEUR","1")!="0"
    existant=serveur_existant(port)
    if existant=="datacoach":
        print(f"DataCoach est déjà démarré sur {adresse}.")
        if ouvrir:
            webbrowser.open(adresse)
        raise SystemExit(0)
    if existant:
        print(f"Le port {port} est utilisé par une autre application. Choisissez un autre port avec PORT.")
        raise SystemExit(1)
    if ouvrir:
        threading.Timer(1.1,lambda:webbrowser.open(adresse)).start()
    uvicorn.run(app,host="127.0.0.1",port=port,access_log=False)
