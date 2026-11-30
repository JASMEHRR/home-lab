"""
Bridge between this laptop (ears, lights, Echo voice) and JARVIS on the tailnet (the brain).

Listens on the Tailscale address only (never 0.0.0.0 or the Wi-Fi/LAN address):
  GET  /health            -> {"ok": true}
  GET  /next?wait=25      -> {"id","text","session","ts"} as soon as a question is transcribed; 204 on timeout
  POST /reply {"id","text"} -> 200, spoken at once; unknown or expired id -> 410
/next and /reply need the X-Bridge-Key header (BRIDGE_KEY in smartcam/.env, generated on first run).

Also a localhost-only port (127.0.0.1:8766) with POST /inject {"text"} for testing without a microphone.
"""
import json
import os
import secrets
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import lights

PORT = 8765
INJECT_PORT = 8766
IST = timezone(timedelta(hours=5, minutes=30))
TAILSCALE = r"C:\Program Files\Tailscale\tailscale.exe"
EXPIRE = 60.0                          # a question nobody answered in this long is dropped
POLLER_FRESH = 40.0                    # JARVIS counts as connected if he polled within this many seconds

_lock = threading.Condition()
_pending = []                          # questions waiting for JARVIS to pick up
_open = {}                             # id -> {"event", "reply", "expired", "at"}
_last_poll = 0.0
_injected = []                         # test questions from /inject, read by jarvis.py
_session_day, _session_n = "", 0


def key():
    k = lights.read_env().get("BRIDGE_KEY")
    if not k:
        k = secrets.token_urlsafe(32)
        lights.save_env_value("BRIDGE_KEY", k)
    return k


def tailnet_ip():
    ip = os.environ.get("BRIDGE_HOST") or lights.read_env().get("BRIDGE_HOST")   # override for local tests only
    if ip:
        return ip
    try:
        out = subprocess.run([TAILSCALE, "ip", "-4"], capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000).stdout.split()
        return out[0] if out else None
    except Exception:
        return None


def new_session():
    """One session per wake: s-<yyyymmdd>-<counter>."""
    global _session_day, _session_n
    day = datetime.now(IST).strftime("%Y%m%d")
    if day != _session_day:
        _session_day, _session_n = day, 0
    _session_n += 1
    return f"s-{day}-{_session_n}"


def connected():
    return time.time() - _last_poll < POLLER_FRESH


def ask(text, session, timeout=8.0):
    """Queues a question for JARVIS and waits up to `timeout` s for his reply text.
    Returns the reply, or None (then the id is expired so a late reply gets 410 and is never spoken)."""
    qid = uuid.uuid4().hex
    item = {"id": qid, "text": text, "session": session, "ts": datetime.now(IST).isoformat(timespec="seconds")}
    entry = {"event": threading.Event(), "reply": None, "expired": False, "at": time.time()}
    with _lock:
        _open[qid] = entry
        _pending.append(item)
        _lock.notify_all()
    entry["event"].wait(timeout)
    with _lock:
        entry["expired"] = True
        reply = entry["reply"]
    return reply


def clean_reply(text):
    """Hard cap 2,500 (Voice Monkey); JARVIS promised <= 300, so longer is logged and cut at a sentence end."""
    text = " ".join(str(text).split())
    if len(text) > 300:
        print(f"bridge: reply was {len(text)} chars (over 300), cutting", flush=True)
        cut = text[:300]
        text = cut[:cut.rfind(".") + 1] if "." in cut[80:] else cut.rsplit(" ", 1)[0] + "."
    return text[:2500]


def _expire_old():
    now = time.time()
    for qid in [q for q, e in _open.items() if now - e["at"] > EXPIRE]:
        _open.pop(qid, None)
    _pending[:] = [p for p in _pending if p["id"] in _open and not _open[p["id"]]["expired"]]


class Handler(BaseHTTPRequestHandler):
    server_version = "JarvisBridge/1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        if obj is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        if secrets.compare_digest(self.headers.get("X-Bridge-Key", ""), key()):
            return True
        self._json(401, {"error": "bad key"})
        return False

    def do_GET(self):
        global _last_poll
        path, _, query = self.path.partition("?")
        if path == "/health":
            return self._json(200, {"ok": True})
        if path != "/next":
            return self._json(404, {"error": "not found"})
        if not self._authed():
            return
        try:
            wait = max(0.0, min(30.0, float(dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("wait", 25))))
        except ValueError:
            wait = 25.0
        end = time.time() + wait
        with _lock:
            _last_poll = time.time()
            while True:
                _expire_old()
                if _pending:
                    item = _pending.pop(0)
                    break
                left = end - time.time()
                if left <= 0:
                    item = None
                    break
                _lock.wait(left)
            _last_poll = time.time()
        if item is None:
            self.send_response(204)
            self.end_headers()
        else:
            self._json(200, item)

    def do_POST(self):
        if self.path != "/reply":
            return self._json(404, {"error": "not found"})
        if not self._authed():
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
            qid, text = str(data["id"]), str(data["text"])
        except Exception:
            return self._json(400, {"error": "need JSON {id, text}"})
        with _lock:
            entry = _open.get(qid)
            if entry is None or entry["expired"]:
                return self._json(410, {"error": "unknown or expired id"})
            entry["reply"] = clean_reply(text)
            entry["event"].set()
        self._json(200, {"ok": True})


class InjectHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path != "/inject":
            self.send_response(404)
            self.end_headers()
            return
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
        with _lock:
            _injected.append(str(data.get("text", "")))
        self.send_response(200)
        self.end_headers()


def take_injected():
    with _lock:
        items, _injected[:] = list(_injected), []
    return items


def start():
    """Starts the bridge on the Tailscale address. Returns the address, or None if Tailscale isn't up."""
    key()
    ip = tailnet_ip()
    started = None
    if ip:
        try:
            srv = ThreadingHTTPServer((ip, PORT), Handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            started = f"{ip}:{PORT}"
            print(f"Bridge: listening on {started} (tailnet only)", flush=True)
        except OSError as e:
            print(f"Bridge: could not listen on {ip}:{PORT}: {e}", flush=True)
    else:
        print("Bridge: Tailscale is not up, bridge off; questions go to the local model", flush=True)
    try:
        inj = ThreadingHTTPServer(("127.0.0.1", INJECT_PORT), InjectHandler)
        threading.Thread(target=inj.serve_forever, daemon=True).start()
    except OSError:
        pass
    return started
