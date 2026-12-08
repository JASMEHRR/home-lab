"""
Phone page for setting Jarvis up from a phone on the same Wi-Fi: mic switches with live levels, CCTV with a
live view (only while CCTV is on), lights, learn a person.

Served on port 8771 to the local network, but every request needs the private key from the link
(JARVIS_PHONE_KEY in smartcam/.env, made on first run). Anyone without it gets 403.
"""
import json
import os
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import face
import lights

PORT = 8771
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "face", "phone.html")


def key():
    k = lights.read_env().get("JARVIS_PHONE_KEY")
    if not k:
        k = secrets.token_urlsafe(12)
        lights.save_env_value("JARVIS_PHONE_KEY", k)
    return k


def passkey():
    """Second secret, typed once on the phone (JARVIS_PHONE_PASS in .env, made on first run)."""
    k = lights.read_env().get("JARVIS_PHONE_PASS")
    if not k:
        k = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
        lights.save_env_value("JARVIS_PHONE_PASS", k)
    return k


def play_announce(path):
    """Plays a voice note from the phone out of the laptop speakers, then deletes it."""
    import subprocess
    try:
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path], timeout=90,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        print("Announce failed:", e, flush=True)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))           # no packet is sent; only asks which route would be used
            return s.getsockname()[0]
        except OSError:
            return None


def link():
    ip = lan_ip()
    return f"http://{ip}:{PORT}/?k={key()}" if ip else ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok(self):
        q = parse_qs(urlparse(self.path).query)
        given = (q.get("k") or [""])[0] or self.headers.get("X-Key", "")
        if secrets.compare_digest(given, key()):
            if not urlparse(self.path).path.startswith("/api/"):
                return True
            if secrets.compare_digest(self.headers.get("X-Pass", "").strip().lower(), passkey().lower()):
                return True
            self.send_response(401)                    # page asks for the passkey
            self.end_headers()
            return False
        self.send_response(403)
        self.end_headers()
        return False

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._ok():
            return
        path = urlparse(self.path).path
        if path == "/":
            with open(PAGE, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/mics":
            self._json(face.MICS["list"]())
        elif path == "/api/feed":                     # live CCTV view: newest picture, only while CCTV is on
            import base64
            import time
            cam = (parse_qs(urlparse(self.path).query).get("cam") or [""])[0]
            empty = {"image": None, "caption": "", "at": 0.0}
            src = face.FEEDS.get(cam, empty) if cam in ("eyetoy", "laptop") else face.LAST_FEED
            img = src["image"]
            if not img or time.time() - src["at"] > 4:
                self.send_response(204)
                self.end_headers()
                return
            body = base64.b64decode(img.split(",", 1)[1])
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Caption", src["caption"].encode("ascii", "ignore").decode())
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/status":
            import effects
            self._json({"state": face._last.get("state"), "text": face._last.get("text", ""), "lightFx": effects.fx_enabled(), "cams": face.cctv_cams(), "volume": __import__("volume").get()})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._ok():
            return
        path = urlparse(self.path).path
        if path == "/api/announce":                   # hold-to-talk voice note, played in the room
            n = int(self.headers.get("Content-Length", 0) or 0)
            if not 0 < n <= 3_000_000:
                return self._json({"error": "too big"}, 413)
            import tempfile
            fd, tmp = tempfile.mkstemp(suffix=".webm")
            with os.fdopen(fd, "wb") as f:
                f.write(self.rfile.read(n))
            threading.Thread(target=play_announce, args=(tmp,), daemon=True).start()
            return self._json({"ok": True})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
        except ValueError:
            return self._json({"error": "bad json"}, 400)
        if path == "/api/mics":
            face.MICS["set"](str(data.get("name", "")), bool(data.get("on", True)))
            self._json({"ok": True})
        elif path == "/api/cmd":
            face.run_text(data.get("text", ""), silent=data.get("silent") is True)
            self._json({"ok": True})
        elif path == "/api/volume":                    # laptop speakers: {"level": 0-100} and/or {"muted": bool}
            import volume
            try:
                if "level" in data:
                    volume.set_level(int(data["level"]))
                if "muted" in data:
                    volume.set_mute(data["muted"] is True)
            except (ValueError, TypeError, OSError):
                return self._json({"error": "bad volume"}, 400)
            self._json(volume.get() or {})
        else:
            self._json({"error": "not found"}, 404)


def start():
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError as e:
        print("Phone page not started:", e, flush=True)
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Phone page: {link() or 'no Wi-Fi address'}  (needs the key in the link)", flush=True)
