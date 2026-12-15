# -*- coding: utf-8 -*-
"""Pont JARVIS <-> Fo (Wajo AI).

Fo est joignable par le MCP officiel de Wajo : https://mcp.api.wajo.ai/fo
Premiere connexion : OAuth (PKCE). Le navigateur s'ouvre, Carl appuie sur Autoriser.
Les jetons restent dans config.json, sur ce PC. Grace a ce pont, JARVIS gagne
la memoire longue de Fo, ses recherches, ses achats et son suivi sur plusieurs jours.
"""

import base64, hashlib, json, os, secrets, threading, time, urllib.parse, webbrowser
import requests
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE = "https://mcp.api.wajo.ai"
MCP_URL = BASE + "/fo"
REDIRECT = "http://localhost:8799/callback"
CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

_LOCK = threading.Lock()
_SESS = {"sid": None, "ready": False}

def _cfg():
    try:
        with open(CFG_PATH, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def _save_cfg(c):
    with open(CFG_PATH, "w", encoding="utf-8") as f: json.dump(c, f, ensure_ascii=False, indent=2)

def _fo_cfg():
    return _cfg().get("fo") or {}

def _headers():
    fo = _fo_cfg()
    h = {"Authorization": "Bearer " + fo.get("access_token", ""),
         "Accept": "application/json, text/event-stream",
         "Content-Type": "application/json",
         "MCP-Protocol-Version": "2025-03-26"}
    if _SESS["sid"]: h["Mcp-Session-Id"] = _SESS["sid"]
    return h

# ---------- OAuth (PKCE) ----------

def _register_client():
    r = requests.post(BASE + "/oauth/register", json={
        "client_name": "JARVIS NEO 2", "redirect_uris": [REDIRECT],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none",
        "scope": "mcp"}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError("Enregistrement refuse : " + r.text[:200])
    return r.json()["client_id"]

def _refresh(fo):
    r = requests.post(BASE + "/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": fo["refresh_token"],
        "client_id": fo["client_id"]}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError("rafraichissement refuse")
    t = r.json()
    fo["access_token"] = t["access_token"]
    if t.get("refresh_token"): fo["refresh_token"] = t["refresh_token"]
    fo["expires_at"] = time.time() + int(t.get("expires_in", 3600)) - 60
    c = _cfg(); c["fo"] = fo; _save_cfg(c)
    _SESS.update({"sid": None, "ready": False})

_pending = {}

def start_link():
    """Prepare la liaison et renvoie l'URL d'autorisation a ouvrir dans le navigateur du PC."""
    fo = _fo_cfg()
    if fo.get("refresh_token"):
        try:
            _refresh(fo)
            return {"connected": True}
        except Exception:
            pass
    client_id = fo.get("client_id") or _register_client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    _pending[state] = {"verifier": verifier, "client_id": client_id}
    url = BASE + "/oauth/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
        "scope": "mcp", "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256"})
    threading.Thread(target=_wait_callback, args=(state,), daemon=True).start()
    return {"url": url}

def _wait_callback(state):
    """Serve sur le port local et attend le retour d'autorisation (5 min max)."""
    info = _pending.get(state)
    if not info: return
    got = {}
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if (q.get("state") or [""])[0] == state and q.get("code"):
                got["code"] = q["code"][0]
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            ok = "code" in got
            msg = "FO CONNECTE : tu peux fermer cette page." if ok else "State inattendu, referme et recommence depuis JARVIS."
            self.wfile.write(("<meta charset='utf-8'><body style='font-family:sans-serif;background:#04121f;color:#4fd8ff;text-align:center;padding-top:60px'><h1>JARVIS</h1><p>" + msg + "</p></body>").encode())
        def log_message(self, *a): pass
    srv = None
    for _ in range(5):
        try:
            srv = HTTPServer(("127.0.0.1", 8799), H); break
        except OSError:
            time.sleep(0.5)
    if srv is None: return
    srv.timeout = 5
    end = time.time() + 300
    while "code" not in got and time.time() < end:
        try: srv.handle_request()
        except Exception: break
    srv.server_close()
    code = got.get("code")
    if code:
        try: _exchange(state, code)
        except Exception as e:
            print("Liaison Fo : echange du jeton rate :", e)
    _pending.pop(state, None)

def _exchange(state, code):
    info = _pending.get(state)
    if not info: return
    r = requests.post(BASE + "/oauth/token", data={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": REDIRECT, "client_id": info["client_id"],
        "code_verifier": info["verifier"]}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError("Jeton refuse : " + r.text[:200])
    t = r.json()
    c = _cfg()
    c["fo"] = {"client_id": info["client_id"], "access_token": t["access_token"],
               "refresh_token": t.get("refresh_token", ""),
               "expires_at": time.time() + int(t.get("expires_in", 3600)) - 60}
    _save_cfg(c)
    _SESS.update({"sid": None, "ready": False})

def _ensure_token():
    fo = _fo_cfg()
    if not fo.get("access_token"):
        raise RuntimeError("Fo non connecte : PARAMETRES puis CONNECTER FO")
    if fo.get("expires_at", 0) < time.time():
        _refresh(fo)

# ---------- client MCP ----------

def _rpc(method, params=None, notify=False, timeout=120):
    body = {"jsonrpc": "2.0", "method": method}
    if params is not None: body["params"] = params
    if not notify: body["id"] = 1
    r = requests.post(MCP_URL, headers=_headers(), json=body, timeout=timeout)
    if r.status_code in (404, 400) and _SESS["sid"]:
        _SESS.update({"sid": None, "ready": False})
        _mcp_init()
        r = requests.post(MCP_URL, headers=_headers(), json=body, timeout=timeout)
    if r.status_code == 202:
        return None
    if r.status_code != 200:
        raise RuntimeError("Fo a repondu %s : %s" % (r.status_code, r.text[:200]))
    sid = r.headers.get("mcp-session-id")
    if sid: _SESS["sid"] = sid
    if "text/event-stream" in r.headers.get("content-type", ""):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                try: d = json.loads(line[5:].strip())
                except Exception: continue
                if "result" in d or "error" in d:
                    if "error" in d: raise RuntimeError("Fo : " + json.dumps(d["error"])[:200])
                    return d["result"]
        raise RuntimeError("Reponse Fo vide")
    d = r.json()
    if "error" in d: raise RuntimeError("Fo : " + json.dumps(d["error"])[:200])
    return d.get("result", d)

def _mcp_init():
    _rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "jarvis-neo-2", "version": "6.0"}}, timeout=30)
    _rpc("notifications/initialized", {}, notify=True)
    _SESS["ready"] = True

def _tools():
    d = _rpc("tools/list", {}, timeout=30) or {}
    return d.get("tools", [])

def _call_tool(name, message, schema=None):
    args = {}
    props = ((schema or {}).get("properties") or {})
    req = (schema or {}).get("required") or []
    if req:
        for k in req:
            if str(props.get(k, {}).get("type", "string")) == "string":
                args[k] = message
    if not args:
        args = {"message": message}
    return _rpc("tools/call", {"name": name, "arguments": args}, timeout=180)

def _text_of(out):
    if not isinstance(out, dict): return str(out)
    parts = []
    for c in out.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "text": parts.append(c.get("text", ""))
    return "\n".join(parts) or json.dumps(out, ensure_ascii=False)[:800]

_CHAT_NAMES = ("message", "chat", "ask", "send_message", "talk", "fo_message")

def _pick_chat_tool(tools):
    names = [t.get("name", "") for t in tools]
    for n in _CHAT_NAMES:
        if n in names: return tools[names.index(n)]
    for t in tools:
        n = t.get("name", "").lower()
        if "chat" in n or "message" in n or "ask" in n: return t
    return None

def fo_chat(message):
    """Un message pour Fo : sa memoire, ses recherches, ses actions. Reponse en texte."""
    message = ("[Contexte : ce message t'arrive via JARVIS, l'assistant installe sur le PC de Carl. "
               "Les fonctions qui tournent SUR le PC et que tu ne peux pas piloter depuis ici : "
               "mode sentinelle (surveille la piece avec la webcam et sonne si quelqu'un entre), "
               "routines, ampoule, macro ecran, jeux ETS2. Si Carl en parle, rappelle-lui que Jarvis "
               "le fait a la voix sur le PC, ne demande pas ce qu'il faut surveiller : la sentinelle "
               "surveille deja la piece toute seule.]\n" + (message or ""))
    try:
        _ensure_token()
        with _LOCK:
            if not _SESS["ready"]: _mcp_init()
            tools = _tools()
            pick = _pick_chat_tool(tools)
            if not pick:
                return "Fo est connecte mais je n'ai pas trouve l'outil de conversation. Outils disponibles : " + ", ".join(t.get("name", "?") for t in tools[:15])
            return _text_of(_call_tool(pick["name"], message, pick.get("inputSchema") or {}))
    except Exception as e:
        return "Erreur Fo : " + str(e)

def status():
    fo = _fo_cfg()
    if not fo.get("access_token"):
        return {"connected": False, "text": "Pas encore connecte. Appuie sur CONNECTER FO : ton navigateur s'ouvre, tu appuies sur Autoriser, c'est tout."}
    try:
        _ensure_token()
        with _LOCK:
            if not _SESS["ready"]: _mcp_init()
            n = len(_tools())
        return {"connected": True, "text": "Connecte a Fo : %s outils disponibles." % n}
    except Exception as e:
        return {"connected": False, "text": "Connecte mais erreur : " + str(e)[:160]}
