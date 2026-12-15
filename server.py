# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Serveur : API + app mobile (PWA) + WebSocket temps réel."""
import asyncio, json, os, re, shutil, socket, subprocess, threading, time
import requests
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from agent import Agent, _config, actions
import journal as journal_mod
import routines as routines_mod
import ets2 as ets2_mod
import obs as obs_mod
import modes as modes_mod
import conseil as conseil_mod
import sentinelle as sentinelle_mod

BASE = os.path.dirname(os.path.abspath(__file__))

from contextlib import asynccontextmanager
@asynccontextmanager
async def lifespan(app):
    global _main_loop
    _main_loop = asyncio.get_running_loop()
    if os.environ.get("JARVIS_NO_BROWSER") != "1":
        threading.Timer(1.5, lambda: _open_ui()).start()
    routines_mod.start_poller(5)
    try:
        modes_mod.start_auto()
    except Exception:
        pass
    try:
        if sentinelle_mod.start():
            speak("Sentinelle réactivée. La pièce est sous surveillance.")
    except Exception:
        pass
    try:
        conseil_mod.start_watch()
    except Exception:
        pass
    yield

def _open_ui():
    try:
        import webbrowser
        webbrowser.open("http://localhost:8000")
    except Exception:
        pass

app = FastAPI(lifespan=lifespan)
clients = set()          # websockets connectés
lock = threading.Lock()  # un agent à la fois

_main_loop = None

def push(event):
    """Envoi sur la boucle principale, depuis n'importe quel thread."""
    try:
        data = json.dumps(event, ensure_ascii=False)
        loop = _main_loop
        if loop is None or loop.is_closed():
            return
        for ws in list(clients):
            asyncio.run_coroutine_threadsafe(ws.send_text(data), loop)
    except Exception:
        pass

def ask_user(question):
    """Confirmation d'action sensible : attend la réponse du téléphone/PC (max 120 s)."""
    if not clients:
        push({"type": "answer", "text": "Action sensible bloquée : je ne peux pas te demander la confirmation (interface non connectée). Relance-moi quand l'interface est ouverte."})
        return False
    push({"type": "confirm", "question": question})
    box = {"answer": None}
    app.state.pending_confirm = box
    for _ in range(240):
        if box["answer"] is not None: return box["answer"]
        time.sleep(0.5)
    return False

app.mount("/vendor", StaticFiles(directory=os.path.join(BASE, "mobile", "vendor")), name="vendor")
app.mount("/avatar", StaticFiles(directory=os.path.join(BASE, "mobile", "avatar")), name="avatar")

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept(); clients.add(ws)
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            t = msg.get("type")
            if t == "confirm_answer":
                if getattr(app.state, "pending_confirm", None):
                    app.state.pending_confirm["answer"] = bool(msg.get("answer"))
            elif t == "chat":
                text = msg.get("text", "").strip()
                if not text: continue
                asyncio.get_event_loop().create_task(handle_chat(text))
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)

async def handle_chat(text):
    await asyncio.get_event_loop().run_in_executor(None, run_agent, text)

last_chat = 0.0            # dernier moment où Carl a parlé
chat_pending = threading.Event()

@app.post("/api/fo_connect")
def api_fo_connect():
    import threading as _th, fo_bridge, webbrowser
    d = fo_bridge.start_link()
    if d.get("url"):
        def _open(): 
            try: webbrowser.open(d["url"])
            except Exception: pass
        _th.Thread(target=_open, daemon=True).start()
        d["msg"] = "Page Wajo ouverte (ou lien ci-dessous) : appuie sur Autoriser, depuis le PC."
    elif d.get("connected"):
        d["msg"] = "Fo est deja connecte."
    return d

@app.get("/api/fo_status")
def api_fo_status():
    import fo_bridge
    return fo_bridge.status()

def run_agent(text):
    global last_chat
    last_chat = time.time()
    chat_pending.set()
    try:
        if not lock.acquire(timeout=3):
            msg = "Je termine une action en cours. Redemande-moi dans un instant."
            push({"type": "answer", "text": msg})
            return msg
        try:
            a = Agent(on_status=lambda s: push({"type": "status", "text": s}),
                      on_confirm=lambda q: ask_user(q))
            out = a.run(text)
            shot = getattr(a, "last_screenshot", None)
            payload = {"type": "answer", "text": out}
            if shot and os.path.exists(shot):
                payload["image"] = "/file/" + os.path.basename(shot)
            push(payload)
            return out
        finally:
            lock.release()
    finally:
        chat_pending.clear()
        last_chat = time.time()

async def handle_chat(text):
    await asyncio.get_event_loop().run_in_executor(None, run_agent, text)

@app.post("/api/chat")
async def api_chat(body: dict = None):
    """Fallback sans WebSocket : le téléphone ou un navigateur sans ws peut parler a JARVIS."""
    body = body or {}
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"text": "Message vide."}, status_code=400)
    out = await asyncio.get_event_loop().run_in_executor(None, run_agent, text)
    return {"text": out}

def _file_bytes(p, media="text/html"):
    with open(p, "rb") as f: return Response(f.read(), media_type=media)

@app.get("/")
async def index():
    return _file_bytes(os.path.join(BASE, "mobile", "index.html"))

@app.get("/manifest.json")
async def manifest():
    return _file_bytes(os.path.join(BASE, "mobile", "manifest.json"), "application/json")

@app.get("/favicon.ico")
async def favicon():
    return FileResponse(os.path.join(BASE, "mobile", "index.html"), media_type="image/svg+xml") if False else JSONResponse({}, status_code=204)

@app.get("/file/{name}")
async def get_file(name: str):
    p = os.path.join(actions.DATA_DIR, os.path.basename(name))
    if os.path.exists(p):
        from mimetypes import guess_type
        return _file_bytes(p, guess_type(name)[0] or "application/octet-stream")
    return JSONResponse({"error": "introuvable"}, status_code=404)

@app.get("/api/stats")
async def stats():
    import psutil
    cpu = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory().percent
    d = shutil.disk_usage(os.path.expanduser("~"))
    bat = None
    try:
        s = psutil.sensors_battery()
        if s: bat = {"percent": round(s.percent), "plugged": bool(s.power_plugged)}
    except Exception: pass
    gpu = None
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,name", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            u, name = [x.strip() for x in r.stdout.strip().split(",")]
            gpu = {"util": int(u.replace("%", "")), "name": name[:28]}
    except Exception: pass
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            procs.append((p.info["name"] or "?", round((p.info["memory_info"].rss or 0) / 1e6)))
        except Exception: pass
    procs.sort(key=lambda x: -x[1])
    return {"cpu": round(cpu), "ram": round(ram),
            "disk_free": round(d.free / 1e9), "disk_total": round(d.total / 1e9),
            "bat": bat, "gpu": gpu, "procs": procs[:6]}

@app.get("/api/shortcuts")
async def shortcuts():
    return {"text": actions.recall_shortcuts()}

@app.get("/api/reminders")
async def reminders():
    now = actions.datetime.datetime.now().isoformat(timespec="seconds")
    rem = [r for r in actions._load("reminders.json", []) if (r.get("at") or "") > now]
    rem.sort(key=lambda r: r.get("at") or "")
    return {"items": rem}

@app.get("/api/state")
async def state():
    return {"pc": actions.system_info(), "tasks": actions.list_tasks(),
            "memory": actions.recall(), "mode": _config().get("initiative_mode", "suggest")}

@app.post("/api/speak")
async def api_speak(body: dict):
    text = (body.get("text") or "").strip()
    if not text:
        return {"ok": False}
    threading.Thread(target=speak, args=(text,), daemon=True).start()
    return {"ok": True}

@app.post("/api/speak/stop")
async def api_speak_stop():
    _tts_stop()
    return {"ok": True}

@app.get("/api/config")
async def get_config():
    cfg = _config()
    k = cfg.get("groq_api_key", "")
    masked = (k[:6] + "..." + k[-4:]) if len(k) > 12 else ""
    t = cfg.get("telegram_token", "")
    tm = (t[:6] + "..." + t[-4:]) if len(t) > 12 else ""
    return {"groq_key_set": bool(k), "groq_masked": masked,
            "initiative_mode": cfg.get("initiative_mode", "suggest"),
            "model": cfg.get("model", "openai/gpt-oss-120b"),
            "wake_word": cfg.get("wake_word", True),
            "tts": cfg.get("tts", True), "conversation_mode": cfg.get("conversation_mode", True),
            "brain": cfg.get("brain", "groq"), "user_name": cfg.get("user_name", ""),
            "tg_set": bool(t), "tg_masked": tm}

@app.post("/api/config")
async def set_config(body: dict):
    cfg = _config()
    k = (body.get("groq_api_key") or "").strip()
    if k:
        cfg["groq_api_key"] = k
    if body.get("initiative_mode") in ("off", "suggest", "auto"):
        cfg["initiative_mode"] = body["initiative_mode"]
    if body.get("model"):
        cfg["model"] = body["model"].strip()
    tg = (body.get("telegram_token") or "").strip()
    if tg:
        cfg["telegram_token"] = tg   # le bot se l'apercoit en quelques secondes, sans redemarrage
    if "wake_word" in body:
        cfg["wake_word"] = bool(body["wake_word"])
    if "tts" in body:
        cfg["tts"] = bool(body["tts"])
    if "conversation_mode" in body:
        cfg["conversation_mode"] = bool(body["conversation_mode"])
    if "brain" in body:
        cfg["brain"] = body["brain"] if body["brain"] in ("groq", "fo") else "groq"
    un = (body.get("user_name") or "").strip()
    if un:
        cfg["user_name"] = un[:30]
    with open(os.path.join(BASE, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return {"ok": True, "groq_key_set": bool(cfg.get("groq_api_key"))}

@app.post("/api/mode/{mode}")
async def set_mode(mode: str):
    cfg = _config(); cfg["initiative_mode"] = mode
    with open(os.path.join(BASE, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return {"mode": mode}


# ============================================================
#  BLACK HALO PACK : routines, journal, ETS2, OBS, arret d'urgence
# ============================================================

@app.get("/api/routines")
async def api_routines():
    return {"routines": routines_mod.list_routines()}

@app.post("/api/routines/add")
async def api_routines_add(body: dict = {}):
    try:
        r = routines_mod.add_routine(body.get("nom", "routine"), body.get("trigger", {}),
                                     body.get("actions", []), bool(body.get("enabled", True)))
        if not r:
            return {"ok": False, "erreur": "routine refusee : declencheur invalide ou action non autorisee"}
        push({"type": "status", "text": "routine creee : " + r["nom"]})
        return {"ok": True, "routine": r}
    except Exception as e:
        return {"ok": False, "erreur": str(e)}

@app.post("/api/routines/{rid}/{op}")
async def api_routines_op(rid: str, op: str):
    if op == "delete":
        return {"ok": routines_mod.delete_routine(rid)}
    if op == "toggle":
        r = routines_mod.toggle_routine(rid, None)
        return {"ok": bool(r), "enabled": bool(r and r.get("enabled"))}
    if op == "run":
        return routines_mod.run_now(rid)
    return {"ok": False, "erreur": "operation inconnue"}

@app.post("/api/autostop")
async def api_autostop():
    try:
        modes_mod._pomo_stop.set()
        st = modes_mod._load(); st["mode"] = "normal"; modes_mod._save(st)
    except Exception:
        pass
    return routines_mod.emergency_stop()

@app.post("/api/autoresume")
async def api_autoresume():
    return routines_mod.resume()

@app.get("/api/journal")
async def api_journal(limit: int = 50):
    return {"entries": journal_mod.read(limit)}

@app.get("/api/ets2")
async def api_ets2():
    return ets2_mod.get()

@app.get("/api/obs")
async def api_obs():
    return obs_mod.statut()

@app.get("/api/modes")
async def api_mode():
    return modes_mod.status()

@app.post("/api/modes/{nom}")
async def api_mode_set(nom: str):
    return {"ok": True, "message": modes_mod.set(nom)}

@app.get("/api/conseils")
async def api_conseils():
    d = conseil_mod._load()
    return {"pend": d["pend"], "hist": d.get("hist", [])[-10:]}

@app.post("/api/conseils/{cid}/{op}")
async def api_conseil(cid: str, op: str):
    if op == "apply":
        out = conseil_mod.apply(cid)
    else:
        out = conseil_mod.dismiss(cid)
    return {"ok": True, "resultat": out, "pend": conseil_mod.list_pend()}

async def startup():
    def loop():
        last_init = 0.0
        while True:
            try:
                mode = _config().get("initiative_mode", "suggest")
                quiet = not chat_pending.is_set() and time.time() - last_chat > 180
                if mode != "off" and quiet and time.time() - last_init >= 900 and lock.acquire(blocking=False):
                    last_init = time.time()
                    try:
                        a = Agent(on_status=lambda s: push({"type": "status", "text": s}),
                                  on_confirm=lambda q: (push({"type": "confirm", "question": q}),
                                                        False)[1] if mode == "suggest" else ask_user(q))
                        out = a.initiative()
                        if out and mode == "suggest":
                            push({"type": "idea", "text": out})
                        elif out:
                            push({"type": "answer", "text": "(initiative) " + out})
                    finally:
                        lock.release()
            except Exception:
                pass
            time.sleep(30)  # vérification légère toutes les 30 s, initiative max toutes les 15 min
    threading.Thread(target=loop, daemon=True).start()

# if __name__ == "__main__":
#     cfg = _config()
#     port = cfg.get("port", 8000)
#     print(f"\n  JARVIS NEO 2 en ligne : http://localhost:{port}")
#     print(f"  Depuis ton téléphone (même Wi-Fi) : http://<IP-du-PC>:{port}\n")
#     uvicorn.run(app, host="0.0.0.0", port=port)


# ============================================================
#  JARVIS PARTOUT v2 : voix neurale, VAD, mode conversation, interruption
# ============================================================

def _chunk(text, n=3800):
    return [text[i:i + n] for i in range(0, len(text), n)]

def transcribe_bytes(data, filename):
    """Voix -> texte via Groq Whisper (gratuit avec la cle existante)."""
    key = _config().get("groq_api_key", "")
    if not key:
        return ""
    try:
        r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                          headers={"Authorization": "Bearer " + key},
                          files={"file": (filename, data)},
                          data={"model": "whisper-large-v3", "language": "fr"}, timeout=90)
        return r.json().get("text", "")
    except Exception:
        return ""

_sapi_proc = None

def _sapi(text):
    """Secours : voix Windows si pas de voix neurale possible."""
    t = (text or "").replace('"', "'").replace("`", "'").replace("\n", " ")[:600]
    global _sapi_proc
    _sapi_proc = subprocess.Popen(
        ["powershell", "-NoProfile", "-Command",
         'Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;'
         '$s.Rate=2;$s.Speak("' + t + '")'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)

def _is_error_text(t):
    """Les erreurs ne se lisent pas a voix haute : elles restent a l'ecran."""
    t = (t or "").strip().lower()
    return (t.startswith("erreur") or t.startswith("groq ") or t.startswith("pas de cle")
            or "does not exist" in t[:200] or "erreur d'appel" in t[:120])

_ensembling = False

def _ensure_tts():
    """Installe la voix neurale tout seul si elle manque (sinon : voix robotique Windows)."""
    global _ensembling
    if _ensembling:
        return
    try:
        import edge_tts, pygame  # noqa
        return
    except ImportError:
        pass
    _ensembling = True
    try:
        import sys
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        "edge-tts", "pygame"], timeout=300,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
    finally:
        _ensembling = False

def speak(text):
    """Voix neurale gratuite (edge-tts, bien plus humaine que la voix Windows).
    Renvoie True si la lecture a demarre : l'appelant peut surveiller une interruption."""
    if not text or not _config().get("tts", True):
        return False
    if _is_error_text(text):
        return False
    try:
        if os.name != "nt":
            return False
        _ensure_tts()
        import edge_tts, asyncio, tempfile, pygame
        path = os.path.join(tempfile.gettempdir(), "jarvis_tts.mp3")
        voice = _config().get("tts_voice", "fr-FR-HenriNeural")
        async def _go():
            com = edge_tts.Communicate(text[:900], voice, rate="+5%")
            await com.save(path)
        asyncio.run(_go())
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        return True
    except Exception:
        try:
            _sapi(text)
            _warn_degraded_voice()
        except Exception:
            pass
        return False

_degraded_warned = False

def _warn_degraded_voice():
    """Une seule alerte si la voix neurale est indisponible : la voix Windows de secours
    est bien plus robotique, il faut que Carl comprenne pourquoi elle sonne mal."""
    global _degraded_warned
    if _degraded_warned: return
    _degraded_warned = True
    try:
        push({"type": "status",
              "text": ("Voix de secours Windows utilisee (sonne robotique) : la voix neurale edge-tts "
                       "n'a pas pu demarrer. Relance le PC ou verifie Internet ; details dans le journal.")})
    except Exception:
        pass

def _tts_busy():
    try:
        import pygame
        return bool(pygame.mixer.get_init() and pygame.mixer.music.get_busy())
    except Exception:
        return False

def _tts_stop():
    try:
        import pygame
        pygame.mixer.music.stop()
    except Exception:
        pass
    try:
        if _sapi_proc is not None and _sapi_proc.poll() is None:
            _sapi_proc.terminate()
    except Exception:
        pass

def telegram_loop():
    """Bot Telegram : ordres envoyes depuis n'importe ou dans le monde -> executes sur ce PC."""
    api = None
    off = 0
    while True:
        tok = _config().get("telegram_token", "")
        if not tok:
            time.sleep(10); continue
        if api != "https://api.telegram.org/bot" + tok:
            api = "https://api.telegram.org/bot" + tok
            off = 0
            print("Telegram : bot actif, JARVIS joignable de partout")
        try:
            r = requests.get(api + "/getUpdates", params={"timeout": 50, "offset": off}, timeout=70)
            for u in r.json().get("result", []):
                off = u["update_id"] + 1
                m = u.get("message") or {}
                cid = m.get("chat", {}).get("id")
                if not cid:
                    continue
                text = (m.get("text") or "").strip()
                if not text and m.get("voice"):
                    try:
                        fid = m["voice"]["file_id"]
                        fp = requests.get(api + "/getFile", params={"file_id": fid}, timeout=20).json()["result"]["file_path"]
                        data = requests.get(api + "/file/" + fp, timeout=40).content
                        text = transcribe_bytes(data, "voice.ogg")
                    except Exception:
                        text = ""
                    if not text:
                        requests.post(api + "/sendMessage", timeout=20,
                                      json={"chat_id": cid, "text": "Je n'ai pas compris la voix, renvoie en texte."})
                        continue
                if not text:
                    continue
                cfg = _config()
                if cfg.get("telegram_chat_id") != cid:
                    cfg["telegram_chat_id"] = cid
                    with open(os.path.join(BASE, "config.json"), "w", encoding="utf-8") as f:
                        json.dump(cfg, f, ensure_ascii=False, indent=2)
                push({"type": "status", "text": "Ordre recu de Telegram : " + text[:80]})
                out = run_agent(text) or "..."
                for part in _chunk(out):
                    requests.post(api + "/sendMessage", timeout=20, json={"chat_id": cid, "text": part})
        except Exception:
            time.sleep(5)

def tg_send(text):
    """Envoie un message a Carl sur Telegram (si le bot est branche)."""
    cfg = _config()
    tok = cfg.get("telegram_token", "")
    cid = cfg.get("telegram_chat_id", "")
    if not tok or not cid:
        return False
    try:
        requests.post("https://api.telegram.org/bot" + tok + "/sendMessage",
                      timeout=20, json={"chat_id": cid, "text": text[:4000]})
        return True
    except Exception:
        return False

# --- micro : detection de voix (VAD), tout en local ---
def _rms(a):
    import numpy as np
    return float(np.sqrt(np.mean(a.astype(np.float32) ** 2)))

def wait_for_speech(st, wait_s=12, thresh=220):
    """Attend une voix pendant wait_s. True des que Carl parle."""
    import numpy as np, time
    end = time.time() + wait_s
    while time.time() < end:
        d, _ = st.read(1600)
        if _rms(np.frombuffer(bytes(d), dtype=np.int16)) > thresh:
            return True
    return False

def record_order(st, max_s=15, thresh=220, silence_s=1.2):
    """Capte la voix et s'arrete tout seul quand Carl se tait (plus de duree fixe)."""
    import numpy as np
    chunks = []
    spoke = False
    silent = 0.0
    dur = 0.0
    while True:
        d, _ = st.read(1600)          # 100 ms
        chunks.append(bytes(d)); dur += 0.1
        r = _rms(np.frombuffer(bytes(d), dtype=np.int16))
        if r > thresh:
            spoke = True; silent = 0.0
        elif spoke:
            silent += 0.1
            if silent >= silence_s: break
        if dur >= max_s: break
    return b"".join(chunks)

def speak_and_watch(text, model, st):
    """Parle en ecoutant : dire 'Jarvis' pendant qu'il parle coupe la voix.
    Renvoie 'interrupted' si coupe, sinon None."""
    if not speak(text):
        time.sleep(0.2); return None
    import numpy as np
    while _tts_busy():
        try:
            data, _ = st.read(1280)
            p = model.predict(np.frombuffer(bytes(data), dtype=np.int16))
            if p.get("hey_jarvis", 0) > 0.5:
                _tts_stop()
                return "interrupted"
        except Exception:
            break
    return None

_MUTE = ("muet", "mute", "silence", "tais-toi", "tais toi", "chut")

def _is_mute(txt):
    t = (txt or "").lower()
    return len(t) < 40 and any(w in t for w in _MUTE)

def _go_mute():
    cfg = _config(); cfg["tts"] = False
    with open(os.path.join(BASE, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

def _handle_voice(txt, model, st):
    """Un ordre vocal : mute, ou execution + reponse voix. Renvoie l'etat de la lecture."""
    txt = (txt or "").strip()
    if not txt:
        out = "Je n'ai pas entendu d'ordre."
    elif _is_mute(txt):
        _go_mute()
        push({"type": "answer", "text": "Je me tais. Tu reactives ma voix dans PARAMETRES.", "served": True})
        speak_and_watch("Je me tais.", model, st)
        return "muted"
    else:
        push({"type": "status", "text": "ORDRE : " + txt[:80]})
        out = run_agent(txt)
    push({"type": "answer", "text": out, "served": True})
    return speak_and_watch(out, model, st)

def _pick_input():
    """Choisit le micro : prefere le casque, sinon le micro par defaut de Windows."""
    try:
        import sounddevice as sd
        devs = sd.query_devices()
    except Exception:
        return None
    try:
        default = sd.default.device[0]
    except Exception:
        default = None
    casque = None
    for i, d in enumerate(devs):
        try:
            if int(d.get("max_input_channels", 0)) < 1: continue
        except Exception: continue
        name = (d.get("name") or "").lower()
        if any(k in name for k in ("casque", "headset", "airpods", "wireless", "usb audio")):
            casque = i; break
    return casque if casque is not None else default

def wake_loop():
    """Ecoute permanente, 100 % locale. Deux detecteurs :
    1) le modele 'hey jarvis' (rapide),
    2) des qu'une voix parle (~0,7 s), la phrase est transcrite et prise en compte
       si 'Jarvis' y figure. Rien ne sort du PC avant qu'une voix soit detectee."""
    cfg = _config()
    if not cfg.get("wake_word", True):
        return
    if not cfg.get("groq_api_key"):
        print("Wake word desactive : pas de cle Groq (transcription requise)")
        return
    try:
        import numpy as np, sounddevice as sd, openwakeword
    except Exception as e:
        print("Wake word indisponible (pip install openwakeword sounddevice) :", e)
        return
    try:
        openwakeword.utils.download_models()
    except Exception:
        pass
    try:
        model = openwakeword.Model()
    except Exception as e:
        print("Wake word indisponible :", e)
        return
    dev = _pick_input()
    try:
        if dev is not None:
            print("Micro utilise :", sd.query_devices(dev)["name"])
    except Exception: pass
    print("Ecoute permanente active : dis simplement une phrase avec 'Jarvis' dedans")
    def _ordre(txt, model, st):
        r = _handle_voice(txt, model, st)
        for _ in range(3):
            if not _config().get("conversation_mode", True): break
            if not wait_for_speech(st, 14 if r == "interrupted" else 8): break
            r = _handle_voice(transcribe_bytes(record_order(st), "ordre.wav"), model, st)
            if r == "muted": break
        return r
    from collections import deque
    cooldown = 0.0
    while True:
        try:
            if not _config().get("wake_word", True):
                time.sleep(10); continue
            with sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1280, device=dev) as st:
                ring = deque(maxlen=38)          # ~3 s de garde : le debut de la phrase n'est jamais perdu
                wake_hits = 0
                speech = 0
                while True:
                    data, _ = st.read(1280)
                    a = np.frombuffer(bytes(data), dtype=np.int16)
                    p = model.predict(a)
                    if p.get("hey_jarvis", 0) > 0.35:
                        wake_hits += 1
                        if wake_hits >= 2:       # 160 ms d'affilee : moins de faux negatifs
                            push({"type": "status", "text": "J'ECOUTE..."})
                            if not wait_for_speech(st, 12):
                                speak_and_watch("Je t'ecoute mais je n'entends rien. Reessaie.", model, st)
                            else:
                                _ordre(transcribe_bytes(record_order(st), "ordre.wav"), model, st)
                            break
                    else:
                        wake_hits = 0
                    if _rms(a) > 260:
                        speech += 1
                        if speech >= 8 and time.time() > cooldown:
                            buf = b"".join(ring) + record_order(st, max_s=12, thresh=260, silence_s=1.0)
                            txt = transcribe_bytes(buf, "phrase.wav").strip()
                            if txt and "jarvis" in txt.lower():
                                _ordre(txt, model, st)
                            else:
                                cooldown = time.time() + 4   # pas pour Jarvis : on oublie
                            break
                    else:
                        speech = 0
                    ring.append(bytes(data))
        except Exception:
            time.sleep(3)

threading.Thread(target=telegram_loop, daemon=True).start()
threading.Thread(target=wake_loop, daemon=True).start()


@app.get("/api/sentinelle")
async def api_sentinelle():
    return sentinelle_mod.status()


@app.post("/api/sentinelle/on")
async def api_sentinelle_on(body: dict = {}):
    return sentinelle_mod.activate(body.get("code", ""), body.get("sensitivity", "normal"),
                                   body.get("lock_apps", True))


@app.post("/api/sentinelle/off")
async def api_sentinelle_off(body: dict = {}):
    return sentinelle_mod.deactivate(body.get("code", ""))


def _tailscale_ip():
    """Adresse Tailscale du PC si l'outil est installe, sinon via ipconfig."""
    import shutil as _sh
    cmd = _sh.which("tailscale")
    if not cmd and os.path.exists(r"C:\\Program Files\\Tailscale\\tailscale.exe"):
        cmd = r"C:\\Program Files\\Tailscale\\tailscale.exe"
    try:
        if cmd:
            out = subprocess.run([cmd, "ip", "-4"], capture_output=True, text=True, timeout=5).stdout.strip()
            if out: return out.split()[0]
    except Exception:
        pass
    try:
        if os.name == "nt":
            out = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=5).stdout
            m = re.findall(r"(\d+\.\d+\.\d+\.\d+)", out)
            for ip in m:
                a, b = ip.split(".")[:2]
                if a == "100" and 64 <= int(b) <= 127: return ip
    except Exception:
        pass
    return None


@app.get("/api/adresses")
async def api_adresses():
    """Toutes les adresses ou joindre Jarvis : reseau local + Tailscale."""
    ips = []
    try:
        st = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        st.connect(("8.8.8.8", 80)); ips.append(st.getsockname()[0]); st.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            ip = info[4][0]
            if ip.startswith(("192.168.", "10.", "172.")) and ip not in ips: ips.append(ip)
    except Exception:
        pass
    return {"locales": ips, "tailscale": _tailscale_ip(),
            "port": int(os.environ.get("JARVIS_PORT", "8000"))}


@app.post("/api/dire")
async def api_dire(body: dict):
    """Faire parler Jarvis sur le PC (interphone) : pour parler a quelqu'un dans la piece."""
    texte = (body.get("texte") or "").strip()
    if not texte:
        return JSONResponse({"erreur": "Aucun texte"}, status_code=400)
    texte = texte[:300]
    threading.Thread(target=speak, args=(texte,), daemon=True).start()
    try:
        journal_mod.log("interphone", "Jarvis a dit : " + texte, source="mobile")
    except Exception:
        pass
    return {"ok": True, "dit": texte}


@app.post("/api/parle/audio")
async def api_parle_audio(request: Request):
    """Interphone : le micro du téléphone (WAV) est joué sur les haut-parleurs du PC."""
    data = await request.body()
    if not data or len(data) < 100:
        return JSONResponse({"erreur": "Audio vide"}, status_code=400)
    import io, wave, tempfile, pygame
    try:
        w = wave.open(io.BytesIO(data), "rb")
        nch, sw, fr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        pcm = w.readframes(w.getnframes())
        w.close()
    except Exception:
        return JSONResponse({"erreur": "Audio illisible (WAV attendu)"}, status_code=400)
    if not pcm:
        return JSONResponse({"erreur": "Audio vide"}, status_code=400)
    tmp = os.path.join(tempfile.gettempdir(), "jarvis_parle.wav")
    ow = wave.open(tmp, "wb")
    ow.setnchannels(nch); ow.setsampwidth(sw); ow.setframerate(fr)
    ow.writeframes(pcm); ow.close()
    def _play():
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass
            pygame.mixer.music.load(tmp)
            pygame.mixer.music.play()
        except Exception as e:
            print("parle/audio :", e)
    threading.Thread(target=_play, daemon=True).start()
    try:
        journal_mod.log("interphone", "Carl a parlé à travers la caméra (" + str(len(pcm) // (2 * nch)) + " échantillons)", source="mobile")
    except Exception:
        pass
    return {"ok": True, "secondes": round(len(pcm) / (sw * nch * fr), 1)}


@app.get("/api/camera/shot")
async def api_camera_shot():
    import cv2, sentinelle as _S
    if not _S.vue_acquire():
        return JSONResponse({"erreur": "Webcam indisponible"}, status_code=503)
    try:
        ok, img = _S.vue_read()
        if not ok or img is None:
            return JSONResponse({"erreur": "Image indisponible"}, status_code=503)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if not ok:
            return JSONResponse({"erreur": "Encodage impossible"}, status_code=503)
        return Response(content=buf.tobytes(), media_type="image/jpeg")
    finally:
        _S.vue_release()


@app.get("/api/camera/stream")
async def api_camera_stream():
    """Vue en direct de la webcam : MJPEG, utilisable dans <img src=...>."""
    import cv2, sentinelle as _S, time as _t

    def gen():
        if not _S.vue_acquire():
            yield b"--frame\r\nContent-Type: text/plain\r\n\r\nwebcam indisponible\r\n\r\n"
            return
        blanks = 0
        try:
            while True:
                try:
                    ok, img = _S.vue_read()
                except Exception:
                    ok, img = False, None
                if not ok or img is None:
                    blanks += 1
                    if blanks > 240: return   # 2 min de tenue : la vue ne meurt pas au premier accroc
                    _t.sleep(0.5); continue
                blanks = 0
                ok2, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok2:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                _t.sleep(0.2)
        finally:
            _S.vue_release()

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


if __name__ == "__main__":
    cfg = _config()
    port = cfg.get("port", 8000)
    print(f"\n  JARVIS NEO 2 en ligne : http://localhost:{port}")
    print(f"  Depuis ton téléphone (même Wi-Fi) : http://<IP-du-PC>:{port}\n")
    uvicorn.run(app, host="0.0.0.0", port=port)
