# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Registre d'actions : tout ce que l'agent peut faire sur le PC."""
import os, sys, glob, shutil, subprocess, json, time, platform, threading, datetime, re, urllib.parse, urllib.request
import psutil

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"

# imports optionnels (bloquent jamais le serveur)
try:
    import pyautogui
    pyautogui.FAILSAFE = False
except Exception:
    pyautogui = None
try:
    import mss
except Exception:
    mss = None

APPS = {
    # nom : (windows, mac, linux)
    "notepad": ("notepad", "textedit", "gedit"),
    "calculator": ("calc", "calculator", "gnome-calculator"),
    "chrome": ("chrome", "google chrome", "google-chrome"),
    "edge": ("msedge", "safari", "firefox"),
    "explorer": ("explorer", "finder", "nautilus"),
    "cmd": ("cmd", "terminal", "xterm"),
    "powershell": ("powershell", "terminal", "xterm"),
    "spotify": ("spotify", "spotify", "spotify"),
    "discord": ("discord", "discord", "discord"),
    "steam": ("steam", "steam", "steam"),
    "word": ("winword", "microsoft word", "libreoffice --writer"),
    "excel": ("excel", "microsoft excel", "libreoffice --calc"),
    "vscode": ("code", "visual studio code", "code"),
    "taskmanager": ("taskmgr", "activity monitor", "gnome-system-monitor"),
    "settings": ("ms-settings:", "open -b com.apple.systempreferences", "gnome-control-center"),
}

# ---------- mémo / notes / tâches ----------
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)

def _load(name, default):
    p = os.path.join(DATA_DIR, name)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f: return json.load(f)
        except Exception: pass
    return default

def _save(name, data):
    with open(os.path.join(DATA_DIR, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ---------- outils ----------

def sh(cmd, timeout=60):
    """Commande shell (PowerShell sous Windows)."""
    if IS_WIN:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout)
    else:
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    return (out + ("\n[erreur] " + err if err else ""))[:4000] or "OK (aucune sortie)"

def _process_names():
    names = set()
    try:
        for p in psutil.process_iter(["name"]):
            n = (p.info["name"] or "").lower()
            if n: names.add(n)
    except Exception: pass
    return names

_sm_cache = {"t": 0.0, "apps": {}}

def _start_menu_apps():
    """Applications installees : raccourcis du menu Demarrer (Windows). Cache 10 min."""
    import time as _time
    if _time.time() - _sm_cache["t"] < 600:
        return _sm_cache["apps"]
    apps = {}
    try:
        import glob
        for env in ("PROGRAMDATA", "APPDATA"):
            base = os.environ.get(env)
            if base:
                root = os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")
                for path in glob.glob(os.path.join(root, "**", "*.lnk"), recursive=True):
                    stem = os.path.splitext(os.path.basename(path))[0].strip().lower()
                    if stem and stem not in apps:
                        apps[stem] = path
    except Exception:
        pass
    _sm_cache.update({"t": _time.time(), "apps": apps})
    return apps

def search_apps(query=""):
    """Liste ou cherche les applications reellement installees : menu Demarrer + apps connues."""
    q = (query or "").lower().strip()
    names = sorted(set(_start_menu_apps()) | set(APPS))
    if not q:
        return f"{len(names)} applications installees : " + ", ".join(names[:60])
    hits = [n for n in names if all(w in n for w in q.split())]
    return (f"Trouve {len(hits)} pour « {query} » : " + ", ".join(hits[:15])) if hits else f"Rien d'installe ne correspond a « {query} »."

def _resolve_app(name):
    """Retrouve l'app : nom connu, correspondance partielle, puis menu Demarrer."""
    key = name.lower().strip()
    if key in APPS:
        return key, None
    tokens = [w for w in key.replace("-", " ").replace("_", " ").split() if len(w) > 2] or [key]
    def _score(n):
        return sum(1 for w in tokens if w in n)
    best_key, best_s = None, 0
    for k in APPS:
        s = _score(k)
        if s > best_s: best_key, best_s = k, s
    best_lnk, best_ls = None, 0
    for n, path in _start_menu_apps().items():
        s = _score(n)
        if s > best_ls: best_lnk, best_ls = path, s
    if best_ls > best_s and best_lnk:
        return "lnk", best_lnk
    if best_key and best_s:
        return best_key, None
    return None, None

def _launch_cmd(cmd):
    if IS_MAC: subprocess.Popen(["open", "-a", cmd])
    elif IS_WIN:
        if cmd.startswith("ms-settings"): os.startfile(cmd)
        else: subprocess.Popen(cmd, shell=True)
    else: subprocess.Popen(cmd.split(), shell=False)

def open_app(name):
    name = (name or "").strip()
    key, lnk = _resolve_app(name)
    resolved = key is not None or lnk is not None
    before = _process_names()
    try:
        if lnk and IS_WIN:
            os.startfile(lnk)
        elif key:
            _launch_cmd(APPS[key][0 if IS_WIN else 1 if IS_MAC else 2])
        else:
            if IS_WIN: subprocess.Popen(f"start \"\" {name}", shell=True)
            elif IS_MAC: subprocess.Popen(["open", "-a", name])
            else: subprocess.Popen(name.split(), shell=False)
    except Exception as e:
        near = _near_apps(name)
        return (f"Impossible de lancer {name} ({e})." + (f" Proches : {', '.join(near)}." if near else ""))
    time.sleep(2)
    after = _process_names()
    new = after - before
    if new:
        return f"{name} lancé (vérifié : {sorted(new)[0]})."
    if any(w in n for n in after for w in name.lower().split()):
        return f"{name} est déjà en marche."
    if not resolved:
        near = _near_apps(name)
        return (f"Introuvable sur ce PC : {name}." + (f" Proches : {', '.join(near)}." if near else " Rien de proche installé."))
    return f"{name} : la commande est partie mais je ne vois rien de nouveau s'ouvrir. Dis-moi si la fenêtre est là."

def _near_apps(name):
    tokens = [w for w in name.lower().split() if len(w) > 2]
    names = sorted(set(_start_menu_apps()) | set(APPS))
    return [n for n in names if any(w in n for w in tokens)][:5]

def close_app(name):
    killed = []
    for p in psutil.process_iter(["name"]):
        try:
            if name.lower() in (p.info["name"] or "").lower():
                p.terminate(); killed.append(p.info["name"])
        except Exception: pass
    return f"Fermeture demandée : {', '.join(killed) if killed else 'aucun processus trouvé'}"

def list_processes(limit=25):
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
        try:
            mem = round((p.info["memory_info"].rss or 0) / 1e6, 1)
            procs.append((p.info["cpu_percent"] or 0, p.info["pid"], p.info["name"], mem))
        except Exception: pass
    procs.sort(reverse=True)
    return "\n".join(f"pid {pid} - {name} ({mem} Mo)" for _, pid, name, mem in procs[:int(limit)])

def kill_process(pid):
    try:
        psutil.Process(int(pid)).terminate()
        return f"Processus {pid} arrêté."
    except Exception as e:
        return f"Échec : {e}"

def system_info():
    b = psutil.virtual_memory(); d = shutil.disk_usage(os.path.expanduser("~"))
    cpu = psutil.cpu_percent(interval=0.5)
    bat = ""
    try:
        s = psutil.sensors_battery()
        if s: bat = f"\nBatterie : {round(s.percent)}% ({'en charge' if s.power_plugged else 'sur batterie'})"
    except Exception: pass
    return (f"CPU {cpu}% | RAM {round(b.percent)}% utilisé\n"
            f"Disque : {round(d.free/1e9)} Go libres sur {round(d.total/1e9)} Go{bat}\n"
            f"Machine : {platform.node()} ({platform.system()})")

def screenshot():
    if not (pyautogui or mss): return "Capture impossible (module absent)."
    path = os.path.join(DATA_DIR, f"capture_{int(time.time())}.png")
    try:
        if mss:
            with mss.mss() as s:
                img = s.grab(s.monitors[1])
                mss.tools.to_png(img.rgb, img.size, output=path)
        else:
            pyautogui.screenshot(path)
        return json.dumps({"ok": True, "path": path})
    except Exception as e:
        return f"Capture impossible : {e}"

def list_dir(path="~"):
    p = os.path.expanduser(path)
    if not os.path.isdir(p): return f"Dossier introuvable : {p}"
    items = sorted(os.listdir(p))[:80]
    return "\n".join(("[d] " if os.path.isdir(os.path.join(p, i)) else "[f] ") + i for i in items) or "(vide)"

def read_file(path, max_chars=4000):
    p = os.path.expanduser(path)
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read()[:int(max_chars)]
    except Exception as e: return f"Lecture impossible : {e}"

def write_file(path, content):
    p = os.path.expanduser(path)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(content)
    return f"Écrit dans {p} ({len(content)} caractères)."

def search_files(pattern, root="~"):
    hits = []
    base = os.path.expanduser(root)
    for dirpath, _, _ in os.walk(base):
        for f in glob.glob(os.path.join(dirpath, pattern)):
            hits.append(f)
            if len(hits) >= 40: break
        if len(hits) >= 40: break
    return "\n".join(hits) or "Aucun fichier trouvé."

def create_folder(path):
    p = os.path.expanduser(path); os.makedirs(p, exist_ok=True)
    return f"Dossier créé : {p}"

def delete_path(path):
    p = os.path.expanduser(path)
    if os.path.isdir(p): shutil.rmtree(p)
    else: os.remove(p)
    return f"Supprimé : {p}"

def open_url(url):
    if not re.match(r"^https?://", url): url = "https://" + url
    import webbrowser; webbrowser.open(url)
    return f"Page ouverte : {url}"

def web_search(query, count=5):
    try:
        q = urllib.parse.quote_plus(query)
        req = urllib.request.Request(f"https://duckduckgo.com/html/?q={q}",
                                     headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
        results = re.findall(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html)
        clean = lambda s: re.sub(r"<[^>]+>", "", s).strip()
        out = [f"{i+1}. {clean(t)} -> {u}" for i, (u, t) in enumerate(results[:int(count)])]
        return "\n".join(out) or "Aucun résultat."
    except Exception as e:
        return f"Recherche impossible : {e}"

def download_file(url, dest=""):
    d = os.path.expanduser(dest or os.path.join(DATA_DIR, os.path.basename(urllib.parse.urlparse(url).path) or "fichier"))
    urllib.request.urlretrieve(url, d)
    return f"Téléchargé vers {d}"

def clipboard(action="get", text=""):
    try:
        if IS_WIN:
            if action == "set":
                subprocess.run("clip", input=text.encode("utf-16le"), check=True)
                return "Presse-papiers modifié."
            return sh("powershell -NoProfile -Command Get-Clipboard", timeout=10)[:2000] or "(vide)"
        import pyperclip
        if action == "set": pyperclip.copy(text); return "Presse-papiers modifié."
        return pyperclip.paste() or "(vide)"
    except Exception as e: return f"Presse-papiers indisponible : {e}"

def key_press(key):
    if not pyautogui: return "Contrôle clavier indisponible."
    pyautogui.press(key); return f"Touche {key} envoyée."

def type_text(text):
    if not pyautogui: return "Contrôle clavier indisponible."
    pyautogui.typewrite(text, interval=0.01); return "Texte tapé."

def mouse(action="click", x=0, y=0):
    if not pyautogui: return "Contrôle souris indisponible."
    if action == "move": pyautogui.moveTo(int(x), int(y), duration=0.2)
    elif action == "click": pyautogui.click(int(x), int(y))
    elif action == "doubleclick": pyautogui.doubleClick(int(x), int(y))
    elif action == "rightclick": pyautogui.rightClick(int(x), int(y))
    elif action == "scroll": pyautogui.scroll(int(y) if y else -3)
    return f"Souris : {action}."

def media_key(key):
    if not pyautogui: return "Contrôle média indisponible."
    pyautogui.press(key); return f"Média : {key}."

def set_volume(level):
    if IS_WIN:
        return sh(f"(New-Object -ComObject WScript.Shell) | Out-Null; "
                  f"$o = New-Object -ComObject WScript.Shell; "
                  f"for($i=0;$i -lt 50;$i++){{$o.SendKeys([char]174)}}; "
                  f"$steps = [int]({int(level)}/2); for($i=0;$i -lt $steps;$i++){{$o.SendKeys([char]175)}}", timeout=15)
    return "Volume réglable seulement sous Windows pour l'instant."

def notify(title, message):
    try:
        if IS_WIN:
            esc = lambda s: s.replace("'", "''")
            sh(f"[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
               f"$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
               f"$x=$t.GetElementsByTagName('text'); $x.Item(0).AppendChild($t.CreateTextNode('{esc(title)}'))|Out-Null; "
               f"$x.Item(1).AppendChild($t.CreateTextNode('{esc(message)}'))|Out-Null; "
               f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('JARVIS NEO').Show([Windows.UI.Notifications.ToastNotification]::new($t))", timeout=15)
            return "Notification affichée."
        return "Notification affichée (console)." 
    except Exception as e: return f"Notification impossible : {e}"

def power(action="lock"):
    acts = {"lock": ("rundll32.exe user32.dll,LockWorkStation", "pmset displaysleepnow", "gnome-screensaver-command -l"),
            "sleep": ("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", "pmset sleepnow", "systemctl suspend"),
            "shutdown": ("shutdown /s /t 60", "shutdown -h +1", "shutdown -h +1"),
            "restart": ("shutdown /r /t 60", "shutdown -r +1", "shutdown -r +1")}
    cmd = acts.get(action, acts["lock"])[0 if IS_WIN else 1 if IS_MAC else 2]
    subprocess.Popen(cmd, shell=True)
    return f"Action '{action}' lancée (60 s pour annuler si extinction/redémarrage)."

# ---------- notes / mémoire / tâches / rappels ----------
def remember(fact):
    mem = _load("memory.json", []); mem.append({"fact": fact, "date": datetime.datetime.now().isoformat(timespec="minutes")})
    _save("memory.json", mem[-200:]); return f"Mémorisé : {fact}"

def recall(query=""):
    mem = _load("memory.json", [])
    if not query: return "\n".join(f"- {m['fact']}" for m in mem[-20:]) or "Mémoire vide."
    hits = [m["fact"] for m in mem if query.lower() in m["fact"].lower()]
    return "\n".join(hits) or "Rien trouvé en mémoire."

def add_task(task, due=""):
    tasks = _load("tasks.json", [])
    tasks.append({"task": task, "due": due, "done": False, "created": datetime.datetime.now().isoformat(timespec="minutes")})
    _save("tasks.json", tasks); return f"Tâche ajoutée : {task}" + (f" (échéance {due})" if due else "")

def list_tasks():
    tasks = _load("tasks.json", [])
    open_t = [t for t in tasks if not t["done"]]
    return "\n".join(f"- {t['task']}" + (f" (échéance {t['due']})" if t["due"] else "") for t in open_t) or "Aucune tâche en cours."

def complete_task(task):
    tasks = _load("tasks.json", [])
    for t in tasks:
        if task.lower() in t["task"].lower() and not t["done"]: t["done"] = True; _save("tasks.json", tasks); return f"Tâche terminée : {t['task']}"
    return "Tâche non trouvée."

REMINDERS_FILE = os.path.join(DATA_DIR, "reminders.json")
def add_reminder(message, minutes):
    rem = _load("reminders.json", [])
    when = datetime.datetime.now() + datetime.timedelta(minutes=int(minutes))
    rem.append({"message": message, "at": when.isoformat(timespec="seconds")}); _save("reminders.json", rem)
    return f"Rappel programmé dans {minutes} min : {message}"

def check_reminders():
    rem = _load("reminders.json", []); due = [r for r in rem if r["at"] <= datetime.datetime.now().isoformat(timespec="seconds")]
    if due:
        _save("reminders.json", [r for r in rem if r not in due])
        for r in due: notify("JARVIS NEO - Rappel", r["message"])
        return "Rappels déclenchés : " + " | ".join(r["message"] for r in due)
    return "Aucun rappel arrivé à échéance."

# ---------- vision : voir et interagir avec l'écran ----------
def _vision_cfg():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    try:
        with open(p, "r", encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def _vision(prompt, image_path):
    """Envoie une capture à un modèle de vision (Groq) et renvoie sa réponse."""
    cfg = _vision_cfg()
    key = cfg.get("groq_api_key", "")
    if not key or key.startswith("COLLE"): return "Pas de clé Groq configurée."
    model = cfg.get("vision_model", "meta-llama/llama-4-scout-17b-16e-instruct")
    with open(image_path, "rb") as f:
        import base64
        b64 = base64.b64encode(f.read()).decode()
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": model, "max_tokens": 1024, "messages": [{"role": "user", "content": [
                          {"type": "text", "text": prompt},
                          {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                      ]}]}, timeout=60)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def _shot():
    out = screenshot()
    try: return json.loads(out)["path"]
    except Exception: return None

def see_screen(question="Décris l'écran : fenêtres ouvertes, texte visible, boutons, état général."):
    """L'IA REGARDE l'écran et répond à une question dessus."""
    path = _shot()
    if not path: return "Capture impossible."
    return _vision("Tu vois l'écran du PC de Carl. " + question + " Réponds en français, précis et court.", path)

def click_text(target):
    """Trouve un élément à l'écran par son texte/apparence et clique dessus."""
    path = _shot()
    if not path: return "Capture impossible."
    out = _vision('Sur cette capture d\'écran, trouve : "' + target + '". '
                  "Réponds UNIQUEMENT par du JSON : {\"found\": true/false, \"x\": <pixel x du centre>, \"y\": <pixel y du centre>}. "
                  "Les pixels sont dans les dimensions réelles de l'image.", path)
    try:
        m = re.search(r"\{.*\}", out, re.S)
        d = json.loads(m.group(0))
        if not d.get("found"): return f"'{target}' pas trouvé à l'écran."
        x, y = int(d["x"]), int(d["y"])
        if pyautogui:
            pyautogui.click(x, y)
            return f"Cliqué sur '{target}' en ({x}, {y})."
        return f"'{target}' trouvé en ({x}, {y}) mais contrôle souris indisponible."
    except Exception:
        return "Localisation impossible : " + out[:300]

def type_into(target, text):
    """Clique sur un champ puis tape du texte dedans."""
    c = click_text(target)
    if "Cliqué" not in c: return c
    time.sleep(0.4)
    return type_text(text)

def hotkey(combo):
    """Raccourci clavier, ex: 'ctrl+s', 'win+d', 'alt+tab', 'ctrl+shift+esc'."""
    if not pyautogui: return "Contrôle clavier indisponible."
    keys = [k.strip() for k in combo.lower().split("+")]
    pyautogui.hotkey(*keys)
    return f"Raccourci {combo} envoyé."

SHORTCUTS_FILE = os.path.join(DATA_DIR, "shortcuts.json")
def learn_shortcut(name, keys, context=""):
    """Mémorise un raccourci appris (l'IA l'appelle quand elle en découvre un qui marche)."""
    s = _load("shortcuts.json", {})
    s[name.lower()] = {"keys": keys, "context": context, "learned": datetime.datetime.now().isoformat(timespec="minutes")}
    _save("shortcuts.json", s)
    return f"Raccourci mémorisé : {name} = {keys}" + (f" (dans {context})" if context else "")

def recall_shortcuts(query=""):
    s = _load("shortcuts.json", {})
    if not s: return "Aucun raccourci appris pour l'instant."
    items = [(k, v["keys"], v.get("context", "")) for k, v in s.items()]
    if query:
        items = [i for i in items if query.lower() in i[0].lower() or query.lower() in i[1].lower()]
    return "\n".join(f"{k} = {keys}" + (f" ({ctx})" if ctx else "") for k, keys, ctx in items) or "Rien trouvé."

def fo(message):
    """Demande a Fo, l'assistante Wajo de Carl : sa memoire longue, ses recherches,
    ses achats, son suivi sur plusieurs jours. Pour les gros dossiers."""
    import fo_bridge
    return fo_bridge.fo_chat(message)


def lumiere(action="on", valeur=None, nom=None):
    """Pilote une ampoule Wi-Fi Tuya en local : on / off / brightness (1-100) / couleur (ex rouge ou bleu).
    Necessite une ampoule configuree dans config.json sous "lights" (assistant tinytuya, une seule fois)."""
    try:
        cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    except Exception:
        cfg = {}
    lights = cfg.get("lights") or []
    if not lights:
        return ("Pas d ampoule configuree. Achete une ampoule Wi-Fi Tuya (environ 10 euros), installe-la avec l app "
                "Tuya ou Smart Life, puis lance une seule fois : python -m tinytuya wizard")
    try:
        import tinytuya
    except Exception:
        return "Il manque la librairie : lance install.bat (elle ajoute tinytuya)."
    if nom:
        lights = [l for l in lights if nom.lower() in str(l.get("name", "")).lower()] or lights
    out = []
    for l in lights:
        try:
            d = tinytuya.BulbDevice(l["id"], l.get("ip"), l.get("key"))
            d.set_version(3.3)
            if action == "off":
                d.turn_off(); out.append(l.get("name", "ampoule") + " eteinte")
            elif action in ("brightness", "luminosite"):
                v = max(10, min(100, int(valeur or 80)))
                d.set_brightness_percentage(v); out.append(l.get("name", "ampoule") + " a " + str(v) + " pour cent")
            elif action in ("colour", "couleur"):
                m = {"rouge": (255, 0, 0), "red": (255, 0, 0), "bleu": (0, 0, 255), "blue": (0, 0, 255),
                     "vert": (0, 255, 0), "green": (0, 255, 0), "violet": (128, 0, 255), "orange": (255, 128, 0),
                     "blanc": (255, 255, 255), "white": (255, 255, 255)}
                c = m.get((valeur or "blanc").lower())
                if c:
                    d.set_colour(*c); out.append(l.get("name", "ampoule") + " en " + (valeur or "blanc"))
                else:
                    d.set_white(); out.append(l.get("name", "ampoule") + " en blanc")
            else:
                d.turn_on(); out.append(l.get("name", "ampoule") + " allumee")
        except Exception as e:
            out.append(str(l.get("name", "ampoule")) + " : " + str(e)[:80])
    return "; ".join(out) or "Aucune ampoule joignable."

MODULES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "modules")

def _module_exec(nom, **kw):
    import importlib.util
    p = os.path.join(MODULES_DIR, nom + ".py")
    if not os.path.exists(p):
        return None
    spec = importlib.util.spec_from_file_location("mod_" + nom, p)
    m = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(m)
        return str(m.run(**kw))
    except Exception as e:
        return "Module " + nom + " en erreur : " + str(e)[:200]

def module(action="list", nom=None, code=None, **kw):
    """Gere les modules personnalises de Jarvis (dossier modules/) : list, create (nom + code python avec def run), run (nom), delete (nom)."""
    os.makedirs(MODULES_DIR, exist_ok=True)
    if action == "list":
        fs = sorted(f[:-3] for f in os.listdir(MODULES_DIR) if f.endswith(".py") and not f.startswith("_"))
        return "Modules installes : " + (", ".join(fs) if fs else "aucun") + ". Pour en creer un : Jarvis, cree un module."
    if action == "delete" and nom:
        p = os.path.join(MODULES_DIR, nom.replace(" ", "_") + ".py")
        if os.path.exists(p):
            os.remove(p); return "Module " + nom + " supprime."
        return "Module " + nom + " introuvable."
    if action == "run" and nom:
        r = _module_exec(nom.replace(" ", "_"), **kw)
        return r if r is not None else "Module " + nom + " introuvable."
    if action == "create" and nom and code:
        nom = nom.replace(" ", "_").lower()
        if not nom.replace("_", "").isalnum():
            return "Nom de module invalide (lettres, chiffres, tiret bas)."
        p = os.path.join(MODULES_DIR, nom + ".py")
        open(p, "w", encoding="utf-8").write(code)
        r = _module_exec(nom)
        return "Module " + nom + " cree. Test au lancement : " + (r or "pas de sortie")
    return "Dis par exemple : Jarvis, liste mes modules, ou Jarvis, cree un module dispatcher."


# ============================================================
#  BLACK HALO PACK : controle Windows fin, ETS2, OBS, routines, journal
# ============================================================

def run_command_safe(cmd, timeout=30):
    """Commande shell pour les routines : meme que run_command, le filtrage des
    commandes dangereuses est fait par routines.py avant l'appel."""
    return sh(cmd, timeout=timeout)

def speak_line(text):
    """Fait parler Jarvis (utilise dans les routines)."""
    try:
        import server as _s
        _s.speak((text or "")[:400])
        return "voix envoyee"
    except Exception as e:
        return f"voix indisponible : {e}"

def fenetre(action="lister", nom=None, largeur=None, hauteur=None):
    """Controle des fenetres : lister, focus, minimiser, maximiser, fermer, deplacer, redimensionner.
    Exemples : fenetre('focus','Chrome') / fenetre('maximiser','ETS2') / fenetre('lister')."""
    try:
        import pywinctl
    except Exception:
        return "pywinctl absent : lance install.bat"
    wins = pywinctl.getAllWindows() if IS_WIN else pywinctl.getAllWindows()
    def _match(w):
        if not nom: return True
        return nom.lower() in (w.title or "").lower()
    def _sel():
        cands = [w for w in wins if _match(w)]
        return cands
    if action == "lister":
        return "\n".join(f"{w.title[:70]}" for w in wins[:25]) or "aucune fenetre"
    cands = _sel()
    if not cands:
        return f"fenetre '{nom}' introuvable"
    w = cands[0]
    if action == "focus":
        w.activate(); return f"fenetre au premier plan : {w.title[:50]}"
    if action == "minimiser":
        w.minimize(); return f"fenetre reduite : {w.title[:50]}"
    if action == "maximiser":
        w.maximize(); return f"fenetre agrandie : {w.title[:50]}"
    if action == "fermer":
        w.close(); return f"fenetre fermee : {w.title[:50]}"
    if action == "redimensionner":
        if largeur and hauteur:
            w.size = (int(largeur), int(hauteur))
            return f"taille : {largeur}x{hauteur} ({w.title[:40]})"
        return "donne largeur et hauteur"
    if action == "deplacer":
        return "utilise redimensionner pour la taille ; le deplacement passe par le focus"
    return f"action fenetre inconnue : {action}"

def ets2(**kw):
    """Telemetrie ETS2/ATS reelle (plugin SCS). Renvoie les vraies donnees ou rien."""
    import ets2 as _ets2
    return _ets2.texte()

def obs(**kw):
    """Controle OBS Studio (obs-websocket v5) : statut, scenes, scene, record_start/stop/toggle, mute/unmute."""
    import obs as _obs
    return json.dumps(_obs.action(**kw), ensure_ascii=False)

def routines(**kw):
    """Gerer les routines/automatisations.
    action: list | create | delete | toggle | run | stop | resume
    create: nom, trigger (ex: {'type':'process_start','exe':'eurotrucks2.exe'} ou {'type':'heure','time':'21:00'}
            ou {'type':'intervalle','minutes':30}), actions_list=[{'tool':'open_app','args':{'name':'chrome'}}]."""
    import routines as _r
    a = (kw.get("action") or "list").lower()
    if a == "list":
        rs = _r.list_routines()
        if not rs: return "aucune routine pour l'instant"
        out = []
        for r in rs:
            out.append(f"[{r['id']}] {r['nom']} - {'activee' if r['enabled'] else 'en pause'} - {json.dumps(r['trigger'], ensure_ascii=False)} -> {len(r['actions'])} action(s)")
        return "\n".join(out)
    if a == "create":
        nom = kw.get("nom") or "routine"
        trig = kw.get("trigger") or {}
        acts = kw.get("actions_list") or kw.get("actions") or []
        if not isinstance(acts, list) or not acts:
            return "donne au moins une action"
        bad = [x for x in acts if not _r._allowed(x)]
        if bad:
            return "actions refusees dans une routine (suppression/extinction interdites) : " + json.dumps(bad, ensure_ascii=False)[:200]
        r = _r.add_routine(nom, trig, acts)
        return f"routine creee : [{r['id']}] {r['nom']}"
    if a == "delete":
        return "supprimee" if _r.delete_routine(kw.get("id") or "") else "routine introuvable"
    if a == "toggle":
        r = _r.toggle_routine(kw.get("id") or "", kw.get("enabled"))
        return ("activee" if r and r["enabled"] else "en pause") if r else "routine introuvable"
    if a == "run":
        return json.dumps(_r.run_now(kw.get("id") or ""), ensure_ascii=False)[:300]
    if a == "stop":
        return json.dumps(_r.emergency_stop(), ensure_ascii=False)
    if a == "resume":
        return json.dumps(_r.resume(), ensure_ascii=False)
    return f"action routine inconnue : {a}"

def journal(**kw):
    """Lit le journal des actions recentes (tout ce que Jarvis a fait, quand, et si ca a marche)."""
    import journal as _j
    ents = _j.read(int(kw.get("limit", 20) or 20))
    if not ents: return "journal vide"
    return "\n".join(f"{e['ts']} {e['source']}: {e['action']} {'OK' if e['ok'] else 'ECHEC'} {e['detail'][:120]}" for e in ents)


def mode(nom="normal"):
    """Change de mode contextuel : normal, travail, jeu, appel."""
    try:
        import modes
        return modes.set(nom)
    except Exception as e:
        return f"Mode impossible : {e}"

def conseil(action="list", id=None):
    """Suggestions de la veille : list / apply (exécute) / refuse."""
    try:
        import conseil as c
        if action == "list":
            P = c.list_pend()
            if not P:
                return "Aucune suggestion en attente."
            return "\n".join(f"{x['id']} · {x['titre']} · {x['texte']}" for x in P)
        if not id:
            P = c.list_pend()
            if not P:
                return "Aucune suggestion en attente."
            id = P[0]["id"]
        return c.apply(id) if action == "apply" else c.dismiss(id)
    except Exception as e:
        return f"Conseil impossible : {e}"
