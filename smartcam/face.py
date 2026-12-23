"""
Jarvis's face: a tiny local web server for smartcam/face/ plus a live event stream of his state.
Only listens on this laptop (127.0.0.1). Open http://127.0.0.1:8770 (Jarvis.bat does it full screen).

face.state("listening" | "thinking" | "speaking" | "idle", text="") from anywhere in jarvis.py.
"""
import json
import os
import queue
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORT = 8770
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "face")
_clients = []
_lock = threading.Lock()
_last = {"state": "idle", "text": "", "at": time.time()}


STOP = threading.Event()
COMMANDS = []                          # button presses waiting for jarvis.py
MICS = {"list": lambda: [], "set": lambda name, on: None}   # filled in by jarvis.py
ASK = {"run": None}                    # the small bar's questions: run(text, plain) -> answer; filled in by jarvis.py
EARS = {"on": True}                    # the bar's microphone switch
LISTEN = threading.Event()             # the bar's mic button: listen now, no wake word needed
DICTATE = {"run": None, "end": None}   # run() records until end() and returns {"text"}; filled in by jarvis.py


CAM_CHOICES = ("both", "eyetoy", "laptop")


def cctv_cams():
    """Which cameras CCTV uses (Settings, phone page, Ascend): both, eyetoy or laptop."""
    import lights
    v = lights.read_env().get("JARVIS_CCTV_CAMS", "both").lower()
    return v if v in CAM_CHOICES else "both"


def cctv_sources():
    c = cctv_cams()
    return ("eyetoy", "laptop") if c == "both" else (c,)


SILENT = {"until": 0.0}                                  # phone asked "don't speak in the room"


def run_text(text, silent=False):
    """A button or page sent text. "light effects on/off" flips the switch here; anything else goes to Jarvis."""
    text = str(text)[:200]
    t = text.strip().lower()
    if t.startswith("cctv cameras ") and t[13:] in CAM_CHOICES:
        import lights
        lights.save_env_value("JARVIS_CCTV_CAMS", t[13:])
        return
    if t in ("clear claude light", "clear light"):        # phone / Ascend button: end the steady blue
        with _lock:
            SIGNALS.append("clear")
        return
    if t in ("light effects on", "light effects off"):
        import effects
        effects.set_fx(t.endswith("on"))
        if t.endswith("off"):                              # switching off also ends a steady blue
            with _lock:
                SIGNALS.append("clear")
        return
    if silent:
        import time
        SILENT["until"] = time.time() + 45            # long enough for Jarvis to answer
    with _lock:
        COMMANDS.append(text)


def take_commands():
    with _lock:
        items, COMMANDS[:] = list(COMMANDS), []
    return items               # set when he clicks the orb: drop whatever Jarvis is doing


LAST_FEED = {"image": None, "caption": "", "at": 0.0}   # newest CCTV picture, for the phone's live view
SIGNALS = []                                              # light signals from Claude Code hooks


def take_signals():
    with _lock:
        items, SIGNALS[:] = list(SIGNALS), []
    return items


FEEDS = {}                                                # newest picture per camera: {"eyetoy": {...}, "laptop": {...}}


def feed(image, caption="EyeToy", rec=False, source=None):
    """One live-feed picture (data: URL) for the side panel and the phone's live view."""
    LAST_FEED.update(image=image, caption=caption, at=time.time())
    if source:
        FEEDS[source] = {"image": image, "caption": caption, "at": time.time()}
    msg = json.dumps({"feed": image, "caption": caption, "rec": rec})
    with _lock:
        for q in list(_clients):
            if q.qsize() < 3:                   # a slow window skips pictures rather than lagging
                q.put(msg)


def build():
    """Changes whenever the page files change, so an open window knows to reload itself."""
    try:
        return str(max(int(os.path.getmtime(os.path.join(ROOT, f))) for f in os.listdir(ROOT)
                       if f.endswith((".html", ".js"))))
    except OSError:
        return "0"


def state(name, text="", image=None, caption=""):
    """image: a data: URL to show in the camera pop-up (only sent with this message, not kept)."""
    _last.update(state=name, text=text, at=time.time())
    msg = json.dumps(dict(_last, image=image, caption=caption) if image else _last)
    with _lock:
        for q in list(_clients):
            q.put(msg)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def from_here(self):
        """Only programs on this laptop and Jarvis's own page. Without this any website open in a browser
        could send him orders, or read the phone link."""
        port = self.server.server_address[1]
        own = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in own and (origin is None or origin in {"http://" + o for o in own}):
            return True
        self.send_response(403)
        self.end_headers()
        return False

    def body(self):
        data = json.loads(self.sent or b"{}")
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    def do_POST(self):
        # read it all before any answer: Windows cuts the line when something is left unread
        size = self.headers.get("Content-Length", "")
        self.sent = self.rfile.read(min(65536, int(size))) if size.isdigit() else b""
        if not self.from_here():
            return
        if self.path == "/ping":                      # the bar asks whether Jarvis runs
            self.send_response(204)
            self.end_headers()
        elif self.path == "/listen":                  # the bar's mic button
            LISTEN.set()
            self.send_response(204)
            self.end_headers()
        elif self.path == "/dictate":                 # double-tap right Ctrl: his words for the program in front
            try:
                on = bool(self.body().get("on", True))
            except ValueError:
                self.send_response(400)
                self.end_headers()
                return
            if DICTATE["run"] is None:
                self.send_response(503)
                self.end_headers()
            elif not on:
                DICTATE["end"]()
                self.send_response(204)
                self.end_headers()
            else:
                try:
                    reply = DICTATE["run"]()
                except Exception as e:                # the bar shows why nothing is typed
                    print("dictation error:", type(e).__name__, str(e)[:100], flush=True)
                    reply = {"error": "I couldn't write that down. Try again."}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())
        elif self.path == "/ears":                    # the bar's microphone switch
            try:
                EARS["on"] = bool(self.body().get("on", True))
                self.send_response(204)
            except ValueError:
                self.send_response(400)
            self.end_headers()
        elif self.path == "/ask":                     # the bar: answer this, or say that it is a screen job
            try:
                data = self.body()
                reply = ASK["run"](str(data.get("text", ""))[:2000], bool(data.get("plain"))) if ASK["run"] else None
            except ValueError:
                reply = None
            except Exception as e:                    # the bar then carries on by itself
                print("could not answer the bar:", type(e).__name__, str(e)[:100], flush=True)
                reply = None
            if reply is None:
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())
        elif self.path == "/stop":
            STOP.set()
            self.send_response(204)
            self.end_headers()
        elif self.path == "/mics":                    # settings panel: switch a mic on or off
            try:
                data = self.body()
                MICS["set"](str(data.get("name", "")), bool(data.get("on", True)))
                self.send_response(204)
            except ValueError:
                self.send_response(400)
            self.end_headers()
        elif self.path == "/signal":                  # Claude Code hooks: permission / done / waiting / error
            try:
                data = self.body()
                with _lock:
                    SIGNALS.append(str(data.get("signal", ""))[:20])
                self.send_response(204)
            except ValueError:
                self.send_response(400)
            self.end_headers()
        elif self.path == "/cmd":                     # buttons on the face: run a command as if he said it
            try:
                data = self.body()
                run_text(data.get("text", ""))
                self.send_response(204)
            except ValueError:
                self.send_response(400)
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if not self.from_here():
            return
        if self.path == "/lightfx":                   # settings panel: is the light effects switch on?
            import effects
            body = json.dumps({"on": effects.fx_enabled(), "cams": cctv_cams()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/phone-link":                # settings panel: the private link for the phone page
            import phone
            body = json.dumps({"url": phone.link()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/mics":                      # settings panel: every mic, on/off, live level
            body = json.dumps(MICS["list"]()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/status":                    # lets the launcher avoid opening a second window
            body = json.dumps({"viewers": viewers()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path != "/events":
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        global _ever_viewed, _last_viewer
        q = queue.Queue()
        with _lock:
            _clients.append(q)
            _ever_viewed = True
        try:
            q.put(json.dumps(dict(_last, build=build())))   # the page reloads itself when the build changes
            while True:
                try:
                    msg = q.get(timeout=15)
                    self.wfile.write(f"data: {msg}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")          # keeps the connection open
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with _lock:
                if q in _clients:
                    _clients.remove(q)
                _last_viewer = time.time()


CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
_opened_at = 0.0
_ever_viewed = False
_last_viewer = 0.0


_started = time.time()


def window_closed(grace=2.0, never_opened=120.0):
    """True once the face window has been open and then closed for `grace` seconds (a reload is not a close),
    or if no face window has connected at all `never_opened` seconds after start (Jarvis never runs unseen)."""
    with _lock:
        if _clients:
            return False
    if not _ever_viewed:
        return time.time() - _started > never_opened
    return time.time() - _last_viewer > grace


def viewers():
    with _lock:
        return len(_clients)


def show():
    """Opens the face window if no window is showing it (and not twice within a few seconds)."""
    global _opened_at
    import subprocess
    if viewers() or time.time() - _opened_at < 8 or not os.path.isfile(CHROME):
        return
    _opened_at = time.time()
    subprocess.Popen([CHROME, f"--app=http://127.0.0.1:{PORT}", "--new-window", "--start-maximized"])


def start():
    if not os.path.isdir(ROOT):
        return
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        print("face server not started:", e, flush=True)
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    global _started
    _started = time.time()
    print(f"Face: http://127.0.0.1:{PORT}", flush=True)
