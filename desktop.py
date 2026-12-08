# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Lance le serveur ET ouvre une VRAIE fenêtre d'application (pas un navigateur)."""
import os, subprocess, sys, threading, time
os.environ["JARVIS_NO_BROWSER"] = "1"   # pas d'ouverture navigateur, la fenêtre suffit
import requests, uvicorn
import server

def run_server():
    uvicorn.run(server.app, host="127.0.0.1", port=8000, log_level="warning")

def server_deja_la():
    try:
        requests.get("http://127.0.0.1:8000/api/stats", timeout=1); return True
    except Exception:
        return False

if server_deja_la():
    print("Serveur deja actif sur le port 8000 : on le reutilise")
else:
    threading.Thread(target=run_server, daemon=True).start()
for _ in range(60):                      # on attend que le serveur réponde (max ~12 s)
    try:
        requests.get("http://127.0.0.1:8000/api/stats", timeout=1); break
    except Exception:
        time.sleep(0.2)

def fallback_edge():
    """Pas de fenêtre native possible : fenêtre Edge sans barre d'adresse (rendu identique)."""
    import shutil
    edge = shutil.which("msedge") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if os.path.exists(edge):
        subprocess.Popen([edge, "--app=http://127.0.0.1:8000"])
    else:
        import webbrowser; webbrowser.open("http://127.0.0.1:8000")

def start_hotkeys():
    """F9 global : marche meme si la fenetre JARVIS n'est pas au premier plan."""
    try:
        import keyboard, webview
        def js(win, code):
            try: win.evaluate_js(code)
            except Exception: pass
        def down(e):
            for w in webview.windows: js(w, "typeof pttDown==='function'&&pttDown()")
        def up(e):
            for w in webview.windows: js(w, "typeof pttUp==='function'&&pttUp()")
        keyboard.on_press_key("f9", down)
        keyboard.on_release_key("f9", up)
        print("F9 global actif")
    except Exception as e:
        print("F9 global indisponible (keyboard requis) :", e)

try:
    import webview
    webview.create_window("J.A.R.V.I.S NEO 2", "http://127.0.0.1:8000",
                          width=1360, height=840, background_color="#02060c")
    webview.start(start_hotkeys)
except Exception:
    fallback_edge()
