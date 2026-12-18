"""Point d'entrée : python app.py, puis ouvrez http://127.0.0.1:8000 (s'ouvre tout seul)."""
import os
import threading
import webbrowser

import uvicorn

from server import app

HOTE = "127.0.0.1"  # local uniquement : la démo n'est pas exposée sur le réseau
PORT = int(os.getenv("PORT", "8000"))

if __name__ == "__main__":
    threading.Timer(1.2, lambda: webbrowser.open(f"http://{HOTE}:{PORT}")).start()
    uvicorn.run(app, host=HOTE, port=PORT, log_level="warning")
