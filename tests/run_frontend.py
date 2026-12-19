"""Lance un serveur de test isolé puis le parcours JavaScript/HTTP."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

RACINE = Path(__file__).resolve().parents[1]

def lancer(script):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    origine = f"http://127.0.0.1:{port}"
    env = {**os.environ,"DATACOACH_URL":origine,"PYTHON":sys.executable,
           "FOURNISSEUR":"groq","GROQ_API_KEY":"","OUVRIR_NAVIGATEUR":"0"}
    serveur = subprocess.Popen([sys.executable,"-m","uvicorn","server:app",
        "--no-access-log","--host","127.0.0.1","--port",str(port)],cwd=RACINE,env=env)
    try:
        for _ in range(100):
            if serveur.poll() is not None:
                raise RuntimeError("Le serveur de test s’est arrêté.")
            try:
                with urlopen(origine+"/api/statut",timeout=1) as reponse:
                    if reponse.status==200:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Le serveur de test ne répond pas.")
        subprocess.run(script,cwd=RACINE,env=env,check=True)
    finally:
        serveur.terminate()
        try:
            serveur.wait(timeout=5)
        except subprocess.TimeoutExpired:
            serveur.kill()
            serveur.wait()

if __name__=="__main__":
    if "--browser" in sys.argv:
        lancer([sys.executable,"tests/browser_smoke.py"])
    else:
        lancer(["node","tests/frontend_flow.mjs"])
