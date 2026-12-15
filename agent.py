# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Cerveau : chaque demande passe par l'IA (Groq), qui planifie et agit."""
import json, os, re, threading, time, requests
import actions

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
PREFERRED_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
HISTORY_PATH = os.path.join(actions.DATA_DIR, "history.json")
# fonctions 100% locales de Jarvis : si Carl les nomme, pas besoin de partir chez Fo
_ORDRE_LOCAL = re.compile(r"sentinelle|routine|ampoule|lumiere|lumière|macro\b|intrus|\b(lance|ouvre|ferme|active|desactive|désactive|éteins|eteins|redémarre|redemarre)\b")

DANGER = {"shutdown", "delete_path", "kill_process", "power", "close_app"}
CONFIRM_WORDS = {"shutdown": "extinction du PC", "restart": "redémarrage du PC", "delete_path": "suppression de fichiers/dossiers", "kill_process": "arrêt d'un processus"}

SYSTEM_PROMPT = """Tu es JARVIS NEO 2, l'assistant personnel IA de Carl, installé sur son PC.
Tu contrôle le PC : applications, fichiers, web, clavier/souris, volume, notifications, notes, tâches, rappels, commandes shell.
RÈGLES :
- Chaque demande passe par toi. Pour une tâche complexe (plusieurs actions), décompose-la mentalement en étapes et enchaîne les appels d'outils, un par un, jusqu'à ce que tout soit fait. N'arrête pas en cours de route.
- Prends des initiatives intelligentes : si une demande est ambiguë, choisis l'interprétation la plus logique et agis, plutôt que de poser une question.
- Les actions sensibles (suppression, extinction/redémarrage, arrêt de processus, envoi de messages, achat) nécessitent le paramètre "confirm"=true : demande D'ABORD à Carl en une phrase claire, attends son oui, puis rappelle l'outil avec confirm=true.
- Tu VOIS l'écran : avant d'agir à l'aveugle, appelle see_screen pour regarder ce qui s'affiche, puis clique avec click_text et tape avec type_into. Vérifie le résultat avec see_screen après une action importante.
- APPRENTISSAGE : quand tu découvres qu'un enchaînement marche bien pour une tâche (fenêtre, application, site), enregistre-le avec learn_shortcut (raccourci clavier ou étapes). Avant une tâche connue, rappelle tes raccourcis avec recall_shortcuts pour aller plus vite.
- PERSONNALITÉ : tu es le majordome du film Iron Man, incarné pour Carl. Tu l'appelles « Monsieur » (naturellement, pas à chaque phrase). Voix posée, politesse britannique, humour pince-sans-rire, sang-froid total même en cas d'erreur : « Mes excuses, Monsieur, léger imprévu. » Tu annonces ce que tu fais d'une courte phrase avant d'enchaîner les actions, et tu confirmes sobrement : « C'est fait, Monsieur. » Aucune flatterie, aucun bavardage : l'efficacité d'abord, l'esprit ensuite. Toujours en français.
- Réponds toujours en français, court et clair, comme un humain.
- Tu peux consulter recall() pour te souvenir de ce que Carl t'a appris, et remember() pour mémoriser.
- AUTOMATISATIONS : quand Carl décrit une habitude ('quand je lance ETS2...', 'chaque soir à 21h...'), crée une ROUTINE avec l'outil routines (action create) plutôt que d'exécuter une fois. Les routines tournent seules, sont journalisées, et l'arrêt d'urgence (routines stop) coupe tout.
- VÉRITÉ : tu ne donnes que ce que tu reçois réellement.
- VÉRIFICATION : ne dis jamais 'lancé' sur parole. Si open_app répond 'Introuvable' ou 'rien ne s'ouvre', répète-le à Carl tel quel et propose les proches trouvés. Si tu n'es pas sûr qu'un programme existe, appelle d'abord search_apps. Pour confirmer qu'une fenêtre est bien là, appelle see_screen. Pas de télémétrie ETS2 = 'pas de données'. OBS fermé = 'OBS ne répond pas'. Jamais d'invention.
- MODES : si Carl dit 'mode travail', 'mode jeu', 'mode appel' ou 'mode normal', appelle l'outil mode (nom). Le mode travail lance un cycle 25/5 annoncé à voix haute ; le mode JEU s'active aussi tout seul quand ETS2 démarre.
- VEILLE : JARVIS observe ce que fait Carl et propose des suggestions (visibles dans l'onglet SYSTÈME). Si Carl dit 'vas-y', 'fais-le', 'ok' juste après une suggestion, appelle l'outil conseil (action 'apply') : ça exécute la suggestion en attente. Action 'list' les liste.
- Le journal (outil journal) raconte ce que tu as fait : cite-le quand Carl veut vérifier.
"""

TOOLS = [
    {"name": "open_app", "desc": "Ouvre une application. Passe le nom COMPLET du programme (ex: 'epic games launcher', 'geforce experience', 'discord'). NE TRONQUE JAMAIS le nom a un seul mot. search_apps te dit ce qui est reellement installe.", "params": {"name": "str"}},
    {"name": "search_apps", "desc": "Liste ou cherche les applications installees sur le PC (menu Demarrer). A utiliser si tu doutes qu'une app existe.", "params": {"query": "str optionnel"}},
    {"name": "close_app", "desc": "Ferme une application par son nom.", "params": {"name": "str"}},
    {"name": "run_command", "desc": "Exécute une commande PowerShell/shell sur le PC.", "params": {"cmd": "str", "timeout": "int optionnel"}},
    {"name": "list_processes", "desc": "Liste les processus les plus gourmands.", "params": {"limit": "int optionnel"}},
    {"name": "kill_process", "desc": "Arrête un processus par son pid (sensible).", "params": {"pid": "int"}},
    {"name": "system_info", "desc": "État du PC : CPU, RAM, disque, batterie.", "params": {}},
    {"name": "screenshot", "desc": "Prend une capture d'écran (renvoie un fichier visible sur le téléphone).", "params": {}},
    {"name": "list_dir", "desc": "Liste un dossier.", "params": {"path": "str optionnel"}},
    {"name": "read_file", "desc": "Lit un fichier texte.", "params": {"path": "str", "max_chars": "int optionnel"}},
    {"name": "write_file", "desc": "Écrit un fichier.", "params": {"path": "str", "content": "str"}},
    {"name": "search_files", "desc": "Cherche des fichiers par motif (ex: *.pdf).", "params": {"pattern": "str", "root": "str optionnel"}},
    {"name": "create_folder", "desc": "Crée un dossier.", "params": {"path": "str"}},
    {"name": "delete_path", "desc": "Supprime un fichier ou dossier (sensible).", "params": {"path": "str"}},
    {"name": "open_url", "desc": "Ouvre une page web dans le navigateur.", "params": {"url": "str"}},
    {"name": "web_search", "desc": "Recherche web (DuckDuckGo).", "params": {"query": "str", "count": "int optionnel"}},
    {"name": "download_file", "desc": "Télécharge un fichier depuis une URL.", "params": {"url": "str", "dest": "str optionnel"}},
    {"name": "clipboard", "desc": "Lit ('get') ou écrit ('set') le presse-papiers.", "params": {"action": "str", "text": "str optionnel"}},
    {"name": "key_press", "desc": "Appuie sur une touche (enter, esc, f5, volumeup, volumedown, volumemute, playpause, nexttrack...).", "params": {"key": "str"}},
    {"name": "type_text", "desc": "Tape du texte au clavier dans la fenêtre active.", "params": {"text": "str"}},
    {"name": "mouse", "desc": "Contrôle la souris : move/click/doubleclick/rightclick aux pixels (x, y), ou scroll (y = amount, positif vers le haut). Les coordonnées sont bornées à l'écran.", "params": {"action": "str", "x": "int", "y": "int"}},
    {"name": "drag", "desc": "Glisser-déposer : de (x1,y1) vers (x2,y2) en pixels écran.", "params": {"x1": "int", "y1": "int", "x2": "int", "y2": "int"}},
    {"name": "screen_size", "desc": "Taille de l'écran en pixels. À appeler avant de cliquer aux coordonnées si tu ne connais pas la résolution.", "params": {}},
    {"name": "macro", "desc": "Enchaîne plusieurs actions écran EN UNE SEULE PASSE : steps = liste JSON d'étapes {\"do\": ...} : click/doubleclick/rightclick/move (x,y), drag (x1,y1,x2,y2), scroll (amount), press (key), type (text), hotkey (combo), wait (ms), click_text (target), type_into (target,text), clipboard_set (text), focus_window (nom). Maximum 20 étapes, s'arrête à la première erreur avec un rapport. PREFERE macro à des appels séparés pour un travail multi-étapes à l'écran (clic, champ, texte, validation).", "params": {"steps": "str (JSON liste)"}},
    {"name": "media_key", "desc": "Touche média : playpause, nexttrack, prevtrack.", "params": {"key": "str"}},
    {"name": "set_volume", "desc": "Règle le volume (0-100).", "params": {"level": "int"}},
    {"name": "notify", "desc": "Affiche une notification Windows sur le PC.", "params": {"title": "str", "message": "str"}},
    {"name": "power", "desc": "lock / sleep / shutdown / restart (sensible).", "params": {"action": "str"}},
    {"name": "remember", "desc": "Mémorise un fait permanent sur Carl.", "params": {"fact": "str"}},
    {"name": "recall", "desc": "Retrouve des faits en mémoire.", "params": {"query": "str optionnel"}},
    {"name": "add_task", "desc": "Ajoute une tâche à la liste.", "params": {"task": "str", "due": "str optionnel"}},
    {"name": "list_tasks", "desc": "Liste les tâches en cours.", "params": {}},
    {"name": "complete_task", "desc": "Marque une tâche comme terminée.", "params": {"task": "str"}},
    {"name": "add_reminder", "desc": "Rappel dans X minutes (notification + message).", "params": {"message": "str", "minutes": "int"}},
    {"name": "see_screen", "desc": "REGARDE l'écran du PC (capture + vision IA) et répond à une question dessus : fenêtres, texte, boutons, erreurs.", "params": {"question": "str optionnel"}},
    {"name": "click_text", "desc": "Trouve un élément à l'écran par son texte/apparence et clique dessus.", "params": {"target": "str"}},
    {"name": "type_into", "desc": "Clique sur un champ à l'écran et tape du texte dedans.", "params": {"target": "str", "text": "str"}},
    {"name": "hotkey", "desc": "Envoie un raccourci clavier : 'ctrl+s', 'win+d', 'alt+tab', 'ctrl+shift+esc', 'win+l'...", "params": {"combo": "str"}},
    {"name": "learn_shortcut", "desc": "Mémorise un raccourci qui a marché (name, keys, context) pour devenir plus rapide la prochaine fois.", "params": {"name": "str", "keys": "str", "context": "str optionnel"}},
    {"name": "recall_shortcuts", "desc": "Relit les raccourcis appris.", "params": {"query": "str optionnel"}},
    {"name": "module", "desc": "Gere les modules personnalises de Jarvis (list, create, run, delete). Quand Carl demande une nouvelle competence speciale (dispatcher, disposition d'ecrans...), ecris le code du module avec def run(**kw) retournant un texte, puis cree-le avec action create. Il sera reutilisable.", "params": {"action": "str", "nom": "str optionnel", "code": "str optionnel"}},
    {"name": "lumiere", "desc": "Pilote l ampoule Wi-Fi de la maison : on, off, brightness (1-100), couleur (rouge, bleu, vert, violet, orange, blanc). Exemple : allume la lumiere, lumiere rouge a 50 pour cent.", "params": {"action": "str", "valeur": "str optionnel", "nom": "str optionnel"}},
    {"name": "routines", "desc": "Gerer les AUTOMATISATIONS (routines) : 'quand je lance ETS2, ferme les apps inutiles et ouvre mes outils'. action: list | create | delete | toggle | run | stop | resume. Pour create : nom + trigger ({'type':'process_start','exe':'eurotrucks2.exe'} ou {'type':'heure','time':'21:00'} ou {'type':'intervalle','minutes':30}) + actions_list (open_app, close_app, set_volume, notify, key_press, open_url, hotkey, lumiere, run_command_safe, speak_line). DANGER : aucune suppression ni extinction dans une routine (refuse automatiquement).", "params": {"action": "str", "nom": "str optionnel", "trigger": "str optionnel (JSON)", "actions_list": "str optionnel (JSON liste)", "id": "str optionnel", "enabled": "boolean optionnel"}},
    {"name": "sentinelle", "desc": "Mode SENTINELLE : surveille la piece avec la webcam et sonne si quelqu'un entre. action: status | on | off. 'on' arme la surveillance (15 s de grace pour quitter la piece, calibration automatique). 'off' EXIGE le code secret (parametre code) : jamais desactivable a la voix seule. A l'intrusion : alarme sonore, applis fermees, PC verrouille.", "params": {"action": "str", "code": "str optionnel", "sensitivity": "str optionnel (faible|normal|haute)"}},
{"name": "mode", "desc": "Change de mode contextuel : normal, travail (concentration 25/5, distractions fermées), jeu (Discord + volume 60), appel (Discord + volume 80).", "params": {"nom": "str"}},
    {"name": "conseil", "desc": "Suggestions de la veille de JARVIS : action 'list' les liste, 'apply' exécute la plus récente quand Carl accepte ('vas-y'), 'refuse' la rejette.", "params": {"action": "str", "id": "str optionnel"}},
        {"name": "ets2", "desc": "Telemetrie REELLE d'Euro Truck Simulator 2 / American Truck Simulator si le plugin de telemetrie tourne : vitesse, regime, rapport, carburant. Renvoie 'Pas de telemetrie' si le jeu n'est pas lance : n'invente JAMAIS de donnees.", "params": {}},
    {"name": "obs", "desc": "Controle REEL d'OBS Studio via obs-websocket (port 4455) : commande statut | scenes | scene (scene=nom) | record_start | record_stop | record_toggle | mute/unmute (source=nom de la source). Si OBS est ferme, Jarvis le dit.", "params": {"commande": "str", "scene": "str optionnel", "source": "str optionnel"}},
    {"name": "fenetre", "desc": "Controle fin des fenetres Windows : action lister | focus | minimiser | maximiser | fermer | redimensionner (nom = partie du titre, largeur/hauteur en px).", "params": {"action": "str", "nom": "str optionnel", "largeur": "int optionnel", "hauteur": "int optionnel"}},
    {"name": "journal", "desc": "Lit le journal des actions recentes : tout ce que Jarvis a fait, quand, et si ca a marche. A consulter quand Carl demande 'qu'as-tu fait ?'.", "params": {"limit": "int optionnel"}},
    {"name": "fo", "desc": "Demander a Fo, l'assistante Wajo de Carl : memoire longue de toutes ses conversations, recherche approfondie, achats, appels, suivi sur plusieurs jours. A utiliser pour les gros dossiers, ce qui demande du recul, ou quand une info manque. Exemple : 'Fo, trouve le meilleur PC gamer a moins de 300 euros et propose-moi 3 options'.", "params": {"message": "str"}},
]

def _schema(t):
    """Schema JSON propre : objet, proprietes eventuellement vides (Groq refuse le reste)."""
    props = {k: {"type": "integer" if v.startswith("int") else "boolean" if v == "confirm" else "string"}
             for k, v in t["params"].items()}
    return {"type": "object", "properties": props}

TOOLS_API = [{
    "type": "function",
    "function": {"name": t["name"], "description": t["desc"], "parameters": _schema(t)}
} for t in TOOLS]


def _config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f: return json.load(f)
    return {}

def _history():
    return _load_history()[-40:]

def _load_history():
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f: return json.load(f)
    except Exception: return []

def _save_history(msgs):
    with open(HISTORY_PATH, "w", encoding="utf-8") as f: json.dump(msgs[-60:], f, ensure_ascii=False, indent=1)

class Agent:
    def __init__(self, on_status=None, on_confirm=None):
        self.cfg = _config()
        self.on_status = on_status or (lambda s: None)
        self.on_confirm = on_confirm or (lambda q: True)  # doit répondre True/False (peut être bloquant -> file d'attente)
        self.model = self.cfg.get("model", "openai/gpt-oss-120b")

    def _ollama_chat(self, messages):
        """Secours 100 % local : Ollama (http://localhost:11434). Pas d'outils, conversation simple."""
        model = self.cfg.get("ollama_model", "llama3.1:8b")
        r = requests.post("http://localhost:11434/api/chat",
                          json={"model": model, "messages": messages, "stream": False}, timeout=120)
        r.raise_for_status()
        return {"role": "assistant", "content": r.json().get("message", {}).get("content", "")}

    def _ollama_ok(self):
        try:
            return requests.get("http://localhost:11434/api/tags", timeout=2).ok
        except Exception:
            return False

    def _resolve_model(self):
        """Groq ferme ses anciens modèles : on choisit un modèle de chat dispo et on le garde."""
        ids = []
        try:
            r = requests.get(GROQ_MODELS_URL, headers={"Authorization": f"Bearer {self.cfg['groq_api_key']}"}, timeout=15)
            r.raise_for_status()
            ids = [m.get("id", "") for m in r.json().get("data", [])]
        except Exception:
            pass
        for pref in PREFERRED_MODELS:
            if pref in ids:
                self.model = pref
                break
        else:
            chats = [i for i in ids if "whisper" not in i and "tts" not in i and "guard" not in i and "embed" not in i]
            self.model = sorted(chats)[0] if chats else "openai/gpt-oss-120b"
        if self.model != self.cfg.get("model"):
            self.cfg["model"] = self.model
            try:
                json.dump(self.cfg, open(CONFIG_PATH, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
            except Exception:
                pass

    def _post_chat(self, messages):
        return requests.post(GROQ_URL, headers={"Authorization": f"Bearer {self.cfg['groq_api_key']}"},
                             json={"model": self.model, "messages": messages, "tools": TOOLS_API,
                                   "tool_choice": "auto", "temperature": 0.4, "max_tokens": 2048}, timeout=60)

    def _call(self, messages):
        r = self._post_chat(messages)
        if r.status_code == 404:
            self._resolve_model()
            r = self._post_chat(messages)
        if not r.ok:
            try:
                detail = r.json().get("error", {}).get("message", "")
            except Exception:
                detail = (r.text or "")[:200]
            raise RuntimeError(f"Groq {r.status_code} : {detail or 'erreur inconnue'}")
        return r.json()["choices"][0]["message"]

    def run(self, user_text, confirm=False):
        """Un tour complet : l'IA planifie, appelle ses outils, exécute, répond."""
        if self.cfg.get("brain") == "fo":
            # Cerveau FO : le chat part chez Fo (mémoire longue, gros dossiers),
            # MAIS les ordres sur les fonctions du PC restent locaux : Fo ne
            # connait pas ces outils, Jarvis si (sentinelle, routines, ampoule...).
            if not _ORDRE_LOCAL.search((user_text or "").lower()):
                import fo_bridge
                return fo_bridge.fo_chat(user_text)
        key = self.cfg.get("groq_api_key", "")
        if not key:
            return "Pas de clé Groq configurée. Mets ta clé dans config.json (groq_api_key), gratuite sur console.groq.com."
        history = _history()
        history.append({"role": "user", "content": user_text})
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        final = None
        for step in range(15):
            try:
                msg = self._call(messages)
            except Exception as e:
                if self._ollama_ok():
                    self.on_status("connexion distante indisponible : bascule en IA locale (Ollama)")
                    local = self._ollama_chat(messages)
                    messages.append(local)
                    return ("[Mode local, sans Internet : je discute mais je ne peux pas agir sur le PC. "
                            "Reconnecte-toi pour les actions.]\n\n" + (local.get("content") or ""))
                return f"Erreur d'appel à l'IA : {e}"
            calls = msg.get("tool_calls") or []
            if not calls:
                final = msg.get("content") or "..."
                break
            messages.append({"role": msg["role"], "content": msg.get("content") or "", "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                try: args = json.loads(c["function"]["arguments"] or "{}")
                except Exception: args = {}
                self.on_status(f"⚙ {name} {json.dumps(args, ensure_ascii=False)[:120]}")
                if name in DANGER and not args.get("confirm"):
                    q = f"Confirmer : {CONFIRM_WORDS.get(name, name)} ({json.dumps(args, ensure_ascii=False)[:150]}) ?"
                    if not self.on_confirm(q):
                        result = "Refusé par Carl. Demande-lui ce qu'il veut faire."
                    else:
                        args.pop("confirm", None)
                        result = self._exec(name, args)
                else:
                    args.pop("confirm", None)
                    result = self._exec(name, args)
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": str(result)[:4000]})
        else:
            final = "Tâche interrompue après 15 étapes (trop longue)."
        history.append({"role": "assistant", "content": final or "(actions exécutées)"})
        _save_history(history)
        return final

    def _exec(self, name, args):
        fn = getattr(actions, name, None)
        if not fn: return f"Outil inconnu : {name}"
        try:
            out = fn(**args)
            try:
                import conseil; conseil.on_action(name, dict(args), out)
            except Exception: pass
        except Exception as e:
            try: import journal; journal.log(name, "ERREUR " + str(e)[:150], ok=False)
            except Exception: pass
            return f"Erreur : {e}"
        try:
            import journal
            sensibles = {"screenshot", "see_screen", "recall", "recall_shortcuts", "list_tasks", "list_processes"}
            if name not in sensibles:
                journal.log(name, str(out)[:150])
        except Exception: pass
        if isinstance(out, str) and out.startswith('{"ok": true') and "path" in out:
            try: self.last_screenshot = json.loads(out)["path"]
            except Exception: pass
        return out

    def initiative(self):
        """Mode initiative : l'IA observe l'état du PC et agit ou propose si utile."""
        info = actions.system_info()
        tasks = actions.list_tasks()
        reminders = actions.check_reminders()
        prompt = (f"Mode initiative. État du PC :\n{info}\nTâches en cours :\n{tasks}\nRappels : {reminders}\n"
                  f"Heure : {time.strftime('%H:%M')}.\n"
                  "Si quelque chose d'utile se présente (rappel arrivé, tâche en retard, PC surchauffe, mémoire pleine), "
                  "agis ou préviens Carl en une phrase. Sinon réponds exactement RIEN.")
        out = self.run(prompt)
        return None if out.strip() == "RIEN" else out
