# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Mode sentinelle : alarme quand quelqu'un entre dans la piece.

Activation : appli mobile ou ordre a Jarvis (avec code). Desactivation : code
secret uniquement (appli mobile ou tape sur le PC), jamais a la voix seule.
Detection : webcam (mouvement), calibration au depart pour eviter les fausses
alertes, fond adapte lentement a la lumiere, delai de grace et temps de repos.
"""
import os, json, time, threading, hashlib, secrets, platform, logging

IS_WIN = platform.system() == "Windows"
BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
os.makedirs(DATA_DIR, exist_ok=True)
STORE = os.path.join(DATA_DIR, "sentinelle.json")
_log = logging.getLogger("sentinelle")

DEFAULTS = {"active": False, "code_hash": "", "salt": "", "recovery_hash": "",
            "failed": 0, "cooldown_until": 0, "armed_at": 0, "last_alarm": 0,
            "sensitivity": "normal", "lock_apps": True}

SENS = {           # pixels differents (sur 160x90) et ecart d'intensite
    "faible": (1400, 40),
    "normal": (700, 30),
    "haute": (350, 22),
}
GRACE_S = 15          # secondes de grace apres armement (le temps de sortir)
REST_S = 90           # silence minimum entre deux alertes
MAX_FAILED = 3
COOLDOWN_S = 120      # apres 3 codes faux

_state = {}
_lock = threading.Lock()
_watcher = None
_vue_users = 0
_pause_evt = threading.Event()      # la vue demande la camera -> sentinelle en pause
_cam_free_evt = threading.Event(); _cam_free_evt.set()   # camera libre (pas tenue par la sentinelle)
_cam_users_lock = threading.Lock()

def _load():
    global _state
    try:
        with open(STORE, encoding="utf-8") as f:
            _state = json.load(f)
    except Exception:
        _state = {}
    for k, v in DEFAULTS.items():
        _state.setdefault(k, v)
    return _state

def _save():
    with _lock:
        with open(STORE, "w", encoding="utf-8") as f:
            json.dump(_state, f, indent=1, ensure_ascii=False)

def _hash(code, salt):
    return hashlib.sha256((salt + str(code)).encode("utf-8")).hexdigest()

# ---------------- camera ----------------

def _grab_pair():
    """Renvoie (fond_actuel, image) en niveaux de gris reduits, ou None."""
    global _cam, _bg
    try:
        ok, img = _cam.read()
        if not ok: return None
        import cv2
        small = cv2.resize(img, (160, 90))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return gray
    except Exception:
        return None

_cam = None
_bg = None

def _motion(gray, bg, sens="normal"):
    """Nombre de pixels vraiment differents entre l'image et le fond."""
    import cv2
    diff = cv2.absdiff(gray, bg)
    _, th = cv2.threshold(diff, SENS[sens][1], 255, cv2.THRESH_BINARY)
    return int((th > 0).sum())

def _start_camera():
    """Ouvre la webcam. Aucune fonction feinte : si pas de camera, echec net."""
    global _cam, _bg
    if _cam is not None: return True
    try:
        import cv2
    except Exception:
        return False
    try:
        _cam = cv2.VideoCapture(0)
        ok, img = _cam.read()
        if not ok or img is None:
            _cam.release(); _cam = None; return False
        small = cv2.resize(img, (160, 90))
        _bg = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return True
    except Exception:
        _cam = None; return False

def _stop_camera():
    global _cam, _bg
    try:
        if _cam is not None: _cam.release()
    except Exception: pass
    _cam, _bg = None, None

# ---------------- alarme ----------------

def _alarm(reason):
    """Quelqu'un est entre : alerte sonore, voix, journal, verrouillage."""
    try:
        import journal
        journal.log("sentinelle", "ALERTE : " + reason, source="sentinelle")
    except Exception:
        pass
    def beep_loop():
        if IS_WIN:
            try:
                import winsound
                for _ in range(12): winsound.Beep(1200, 350)
                return
            except Exception: pass
        for _ in range(6):
            print("\a** ALERTE SENTINELLE **", flush=True); time.sleep(1)
    threading.Thread(target=beep_loop, daemon=True).start()
    try:
        import server as _s
        for msg in ("Alerte ! Quelqu'un est entré dans ta pièce !",
                    "Sentinelle : intrusion détectée. Les applications sont verrouillées."):
            threading.Thread(target=_s.speak, args=(msg,), daemon=True).start()
            time.sleep(3)
    except Exception:
        pass
    _lock_apps()

def _lock_apps():
    """Ferme les applis ouvertes et verrouille la session Windows."""
    if not _state.get("lock_apps", True): return
    try:
        import psutil
        keep = {"explorer.exe", "python", "pythonw", "py", "cmd", "conhost", "powershell",
                "svchost", "csrss", "smss", "services", "lsass", "winlogon", "dwm",
                "fontdrvhost", "wininit", "system", "idle", "registry", "memory",
                "searchhost", "shellexperiencehost", "startmenuexperiencehost", "runtimebroker",
                "taskhostw", "sihost", "ctfmon", "audiodg", "dllhost", "wmiprvse",
                "securityhealthservice", "securityhealthsystray", "msedgewebview2"}
        me = os.getpid()
        closed = []
        for pr in psutil.process_iter(["pid", "name"]):
            try:
                nm = (pr.info["name"] or "").lower()
                if not nm or nm.rsplit(".", 1)[0] in keep or nm.startswith(("python", "py.", "jarvis")): continue
                if pr.info["pid"] == me: continue
                pr.kill(); closed.append(nm)
            except Exception: continue
        if closed:
            try:
                import journal
                journal.log("sentinelle", f"{len(closed)} applis fermées", source="sentinelle")
            except Exception: pass
    except Exception: pass
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.user32.LockWorkStation()
        except Exception: pass

# ---------------- veille ----------------

def vue_acquire():
    """La vue camera demande la webcam : la sentinelle se met en pause."""
    global _vue_users
    with _cam_users_lock:
        _vue_users += 1
        _pause_evt.set()
    for _ in range(16):          # ~4 s max : le temps que la sentinelle lache
        if _cam_free_evt.wait(0.25): break
    with _cam_users_lock:
        if _cam is None:
            if not _start_camera():
                vue_release()
                return False
        return True

def vue_release():
    """La vue rend la webcam ; la sentinelle reprendra toute seule."""
    global _vue_users
    with _cam_users_lock:
        _vue_users = max(0, _vue_users - 1)
        if _vue_users == 0:
            _pause_evt.clear()
            if not _state.get("active"):
                _stop_camera()

def _watch_loop():
    global _bg
    _state["armed_at"] = time.time()
    _save()
    sens = _state.get("sensitivity", "normal")
    fail = 0
    while _state.get("active"):
        time.sleep(0.5)
        if _pause_evt.is_set():
            # la vue camera regarde : on lache la webcam le temps necessaire
            _stop_camera()
            _cam_free_evt.set()
            while _pause_evt.is_set() and _state.get("active"):
                time.sleep(0.4)
            if not _state.get("active"):
                _cam_free_evt.set(); return
            fail = 0
            continue
        if time.time() - _state["armed_at"] < GRACE_S: continue
        if _cam is None:
            if not _start_camera():
                fail += 1
                if fail >= 40:   # ~40 s sans image : on previent et on coupe
                    _state["active"] = False; _save(); _cam_free_evt.set()
                    try:
                        import server as _s
                        _s.speak("Sentinelle arrêtée : la caméra ne répond plus.")
                    except Exception: pass
                    return
                continue
            _cam_free_evt.clear()
            fail = 0
            continue
        gray = _grab_pair()
        if gray is None:
            _stop_camera(); _cam_free_evt.set()
            continue
        if _bg is None:            # filet de securite : premiere image = fond
            _bg = gray; continue
        n = _motion(gray, _bg, sens)
        now = time.time()
        if n > SENS[sens][0] and now - _state.get("last_alarm", 0) > REST_S:
            _state["last_alarm"] = now; _save()
            _alarm(f"mouvement détecté ({n} pixels)")
            time.sleep(5)   # laisse l'alarme partir avant de re-regarder
            # reprise : nouveau fond pour ne pas re-alarm sur la meme presence
            g2 = _grab_pair()
            if g2 is not None: _bg = g2
        else:
            # fond qui suit la lumiere assez vite pour qu'un lever de soleil
            # ou une lampe qui monte doucement ne fasse jamais d'alerte
            import cv2
            try: _bg = cv2.addWeighted(_bg, 0.9, gray, 0.1, 0)
            except Exception: pass

def start():
    """Relance la veille au demarrage du serveur si la sentinelle etait active."""
    _load()
    if _state.get("active"):
        if not _start_camera():
            _state["active"] = False; _save(); return False
        t = threading.Thread(target=_watch_loop, daemon=True)
        t.start()
        return True
    return False

# ---------------- api ----------------

def status():
    _load()
    import time as _t
    return {"active": bool(_state.get("active")), "sensitivity": _state.get("sensitivity", "normal"),
            "code_set": bool(_state.get("code_hash")), "failed": int(_state.get("failed", 0)),
            "cooldown": max(0, int(_state.get("cooldown_until", 0) - time.time())),
            "lock_apps": bool(_state.get("lock_apps", True)),
            "camera": (_cam is not None) if _state.get("active") else None,
            "armed_since": _state.get("armed_at") or None,
            "last_alarm": _state.get("last_alarm") or None}

def activate(code, sensitivity="normal", lock_apps=True):
    """Active la sentinelle. Le code devient/redevient le code secret."""
    _load()
    if not str(code or "").strip() or len(str(code).strip()) < 4:
        return {"ok": False, "erreur": "Code trop court : 4 caractères minimum."}
    if sensitivity not in SENS: sensitivity = "normal"
    if not _start_camera():
        return {"ok": False, "erreur": "Aucune webcam détectée : sentinelle non activée (pas de fausse fonction)."}
    # le code de secours n'est regenere que s'il n'existe pas encore
    recovery = None
    if not _state.get("recovery_hash"):
        recovery = "JRVS-" + secrets.token_hex(3).upper()
        _state["recovery_hash"] = _hash(recovery, "secours")
    _state["code_hash"] = _hash(str(code).strip(), "code")
    _state["sensitivity"] = sensitivity
    _state["lock_apps"] = bool(lock_apps)
    _state["active"] = True
    _state["failed"] = 0
    _state["cooldown_until"] = 0
    _save()
    global _watcher
    if not (_watcher and _watcher.is_alive()):
        _watcher = threading.Thread(target=_watch_loop, daemon=True)
        _watcher.start()
    return {"ok": True, "grace_s": GRACE_S, "code_secours": recovery,
            "note": "Note ce code de secours sur ton téléphone : c'est la seule porte de sortie si tu oublies le code."}

def _check(code, which="code"):
    field = "code_hash" if which == "code" else "recovery_hash"
    salt = "code" if which == "code" else "secours"
    return bool(_state.get(field)) and _hash(str(code).strip(), salt) == _state[field]

def deactivate(code):
    """Desactive : code secret OU code de secours. Jamais a la voix seule."""
    _load()
    if not _state.get("active") and not _state.get("code_hash"):
        return {"ok": True, "note": "La sentinelle n'est pas active."}
    if time.time() < _state.get("cooldown_until", 0):
        return {"ok": False, "erreur": "Trop d'essais : réessaie dans %d s." % int(_state["cooldown_until"] - time.time())}
    if _check(code, "code") or _check(code, "secours"):
        _state["active"] = False
        _state["failed"] = 0
        _state["cooldown_until"] = 0
        _save()
        try:
            import journal
            journal.log("sentinelle", "désactivée avec le code", source="sentinelle")
        except Exception: pass
        return {"ok": True}
    _state["failed"] = int(_state.get("failed", 0)) + 1
    if _state["failed"] >= MAX_FAILED:
        _state["cooldown_until"] = time.time() + COOLDOWN_S
        _state["failed"] = 0
    _save()
    return {"ok": False, "erreur": "Code refusé."}
