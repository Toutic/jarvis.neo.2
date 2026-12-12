# -*- coding: utf-8 -*-
"""JARVIS NEO 2 - Routines : les automatisations de Jarvis.

Une routine = un declencheur + une liste d'actions.
Declencheurs : lancement d'un programme (process_start), heure fixe (heure),
intervalle regulier (intervalle). Tout est journalise. Un arret d'urgence coupe tout.
"""
import json, os, re, time, threading, datetime

import actions
import journal

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(BASE, "data", "routines.json")

# actions autorisees dans une routine (pas de suppression, pas d'extinction)
SAFE_ACTIONS = {"open_app", "close_app", "set_volume", "notify", "key_press", "media_key",
                "open_url", "hotkey", "lumiere", "run_command_safe", "speak_line"}
# commandes interdites dans une routine
FORBIDDEN = ("shutdown", "remove-item", "del ", "rd ", "rm ", "format", "reg ", "stop-computer",
             "restart-computer", "kill", "taskkill", "cipher", "del /")

_state = {"stopped": False}
_lock = threading.Lock()

def _load():
    try:
        with open(STORE, "r", encoding="utf-8") as f: return json.load(f)
    except Exception:
        return []

def _save(rs):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(rs, f, ensure_ascii=False, indent=2)

def list_routines():
    return _load()

TRIGGER_TYPES = {"process_start", "heure", "intervalle", "reveil"}

def _valid_trigger(tr):
    """Un declencheur complet, sinon on refuse : pas de routine qui ne partirait jamais."""
    if not isinstance(tr, dict) or tr.get("type") not in TRIGGER_TYPES:
        return False
    t = tr.get("type")
    if t == "process_start" and not (tr.get("exe") or "").strip():
        return False
    if t == "heure" and not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", (tr.get("time") or "").strip()):
        return False
    if t == "intervalle" and not (isinstance(tr.get("minutes"), int) or (str(tr.get("minutes", "")).strip().isdigit())):
        return False
    return True

def _validate_actions(actions_list):
    """Renvoie une erreur si une action n'est pas autorisee : SAFE_ACTIONS seulement,
    commandes interdites toujours refusees. Ce filtre est la seule barriere du site."""
    for a in (actions_list or []):
        if not isinstance(a, dict) or not _allowed(a):
            return False
    return True

def add_routine(nom, trigger, actions_list, enabled=True):
    nom = (nom or "routine").strip()[:60]
    if not _valid_trigger(trigger or {}):
        journal.log("routine_refusee", nom + " : declencheur invalide", ok=False)
        return None
    if not _validate_actions(actions_list or []):
        journal.log("routine_refusee", nom + " : action non autorisee", ok=False)
        return None
    if not (actions_list or []):
        journal.log("routine_refusee", nom + " : aucune action", ok=False)
        return None
    r = {"id": "r" + str(int(time.time() * 1000) % 10000000),
         "nom": nom, "trigger": trigger, "actions": actions_list,
         "enabled": bool(enabled), "last_run": None}
    with _lock:
        rs = _load()
        rs = [x for x in rs if x.get("nom", "").lower() != nom.lower()]
        rs.append(r)
        _save(rs)
    journal.log("routine_creee", nom + " -> " + json.dumps(trigger, ensure_ascii=False)[:120])
    return r

def delete_routine(rid):
    with _lock:
        rs = _load()
        n = len(rs)
        rs = [x for x in rs if x.get("id") != rid]
        _save(rs)
    journal.log("routine_supprimee", rid)
    return len(rs) < n

def toggle_routine(rid, enabled=None):
    with _lock:
        rs = _load()
        for r in rs:
            if r.get("id") == rid:
                r["enabled"] = (not r["enabled"]) if enabled is None else bool(enabled)
                _save(rs)
                journal.log("routine_" + ("activee" if r["enabled"] else "desactivee"), r["nom"])
                return r
    return None

def _allowed(a):
    tool = a.get("tool", "")
    if tool not in SAFE_ACTIONS: return False
    if tool == "run_command_safe":
        cmd = (a.get("args", {}).get("cmd") or "").lower()
        if any(w in cmd for w in FORBIDDEN): return False
    return True

def _exec_action(a, source="routine"):
    tool, args = a.get("tool", ""), dict(a.get("args") or {})
    if not _allowed(a):
        journal.log(tool, "action non autorisee dans une routine", source=source, ok=False)
        return "action non autorisee : " + tool
    fn = getattr(actions, {"run_command_safe": "run_command_safe"}.get(tool, tool), None)
    if tool == "speak_line":
        try:
            import server as _s
            _s.speak(args.get("text", ""))
            return "voix envoyee"
        except Exception:
            return "voix indisponible"
    if not fn: return f"outil inconnu : {tool}"
    try:
        out = fn(**args)
        journal.log(tool, str(out)[:200], source=source)
        return str(out)[:200]
    except Exception as e:
        journal.log(tool, "ERREUR " + str(e)[:200], source=source, ok=False)
        return "erreur : " + str(e)[:150]

def run_now(rid):
    for r in _load():
        if r.get("id") == rid:
            outs = [_exec_action(a, source="routine:" + r["nom"]) for a in r.get("actions", [])]
            with _lock:
                rs = _load()
                for x in rs:
                    if x["id"] == rid: x["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
                _save(rs)
            journal.log("routine_lancee", r["nom"] + " (" + str(len(outs)) + " actions)", source="manuel")
            return {"ok": True, "resultats": outs}
    return {"ok": False, "erreur": "routine introuvable"}

def _check_once(seen, last_fire, interval=5):
    """Un passage du poller : declenche ce qui doit partir. Modifie seen/last_fire."""
    if _state["stopped"]: return
    now = time.time()
    prev = _state.get("last_check") or now
    _state["last_check"] = now
    woke = (now - prev) > interval * 4 + 10   # le processus a ete suspendu : le PC sort de veille
    for r in _load():
        if not r.get("enabled"): continue
        tr = r.get("trigger") or {}
        if woke and tr.get("type") == "reveil":
            run_now(r["id"])
        if not r.get("enabled"): continue
        tr = r.get("trigger") or {}
        t = tr.get("type")
        try:
            if t == "process_start":
                exe = (tr.get("exe") or "").lower()
                if not exe: continue
                running = {p.name().lower() for p in actions.psutil.process_iter(["name"])}
                if exe in running and exe not in seen:
                    seen.add(exe)
                    run_now(r["id"])
                elif exe not in running and exe in seen:
                    seen.discard(exe)
            elif t == "heure":
                hhmm = tr.get("time", "")
                if not hhmm: continue
                now_hm = time.strftime("%H:%M")
                days = tr.get("days", "tous")
                today_ok = (days == "tous") or (time.strftime("%a") in days)
                key = r["id"] + now_hm
                if now_hm == hhmm and today_ok and last_fire.get(key) != time.strftime("%Y-%m-%d"):
                    last_fire[key] = time.strftime("%Y-%m-%d")
                    run_now(r["id"])
            elif t == "intervalle":
                every = max(5, int(tr.get("minutes", 30))) * 60
                key = r["id"]
                if now - last_fire.get(key, 0) >= every:
                    last_fire[key] = now
                    run_now(r["id"])
        except Exception as e:
            journal.log("routine_erreur", r.get("nom", "?") + " : " + str(e)[:150], ok=False)

def emergency_stop():
    _state["stopped"] = True
    journal.log("arret_urgence", "toutes les automatisations suspendues")
    return {"ok": True, "automatisations": "suspendues"}

def resume():
    _state["stopped"] = False
    journal.log("reprise_automatisations", "")
    return {"ok": True, "automatisations": "actives"}

def seed_defaults():
    """Premier lancement : une routine prete (mais en pause) pour le jeu ETS2.
    Steam n'y figure PAS : fermer Steam tuerait le jeu lui-meme."""
    if _load(): return
    add_routine("ETS2 : ferme le superflu",
                {"type": "process_start", "exe": "eurotrucks2.exe"},
                [{"tool": "close_app", "args": {"name": "chrome.exe"}},
                 {"tool": "close_app", "args": {"name": "spotify.exe"}},
                 {"tool": "notify", "args": {"title": "JARVIS",
                        "message": "Mode jeu : les apps inutiles sont fermees."}}],
                enabled=False)

def start_poller(interval=5):
    seen, last_fire = set(), {}
    def loop():
        while True:
            try: _check_once(seen, last_fire, interval)
            except Exception: pass
            time.sleep(interval)
    seed_defaults()
    threading.Thread(target=loop, daemon=True).start()
