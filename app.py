"""Lancer DataCoach sur l'ordinateur local : python app.py."""
import os
import threading
import webbrowser
import uvicorn
from server import app

if __name__ == "__main__":
    port=int(os.getenv("PORT","8000"))
    if os.getenv("OUVRIR_NAVIGATEUR","1")!="0":
        threading.Timer(1.1,lambda:webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app,host="127.0.0.1",port=port,access_log=False)
