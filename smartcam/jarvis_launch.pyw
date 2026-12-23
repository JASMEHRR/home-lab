"""
Starts Jarvis in the background with no console window (run with pythonw).

  (nothing)   the small Jarvis: the orb on the screen (localdive in D:\\Apps), which starts --small by itself
  --small     his ears, lights, cameras and chat, without a window. Ends when the small bar is closed
  --window    the old full window in Chrome. If Jarvis is already running, this just opens it
Log: smartcam/jarvis.log
"""
import os
import runpy
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIBS = r"C:\Users\jasme\posture-pylibs"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
URL = "http://127.0.0.1:8770"
BAR = r"D:\Apps\localdive\venv\Scripts\pythonw.exe"
SMALL = "--small" in sys.argv

if not SMALL and "--window" not in sys.argv and os.path.isfile(BAR):
    subprocess.Popen([BAR, "-m", "localdive", "up"], cwd=os.path.dirname(BAR))   # shows itself if it already runs
    sys.exit()


def running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", 8770)) == 0


def window_open():
    """True if a Jarvis window is already connected (so a click never opens a second one)."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(URL + "/status", timeout=2) as r:
            return json.load(r).get("viewers", 0) > 0
    except Exception:
        return False


def open_window():
    if not window_open():
        subprocess.Popen([CHROME, f"--app={URL}", "--new-window"])


def wait_and_open(seconds=180):
    import time
    for _ in range(int(seconds * 2)):
        if running():
            time.sleep(1.5)                           # an existing window reconnects within a second
            open_window()
            return
        time.sleep(0.5)


# Only one Jarvis, ever: a second click (even while the first is still loading) just opens his window.
import ctypes  # noqa: E402
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\JarvisSingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS: Jarvis is already starting/running
    if not SMALL:
        wait_and_open()
    sys.exit()

sys.path.insert(0, LIBS)
os.environ["PYTHONPATH"] = LIBS


def open_face_when_ready():
    """Waits for Jarvis's face server, then opens the face window (the same way the shortcut does)."""
    import time
    for _ in range(360):                              # up to 3 minutes while the models load
        if running():
            time.sleep(1.5)
            open_window()
            return
        time.sleep(0.5)


import threading  # noqa: E402
if SMALL:
    os.environ["JARVIS_SMALL"] = "1"
    os.environ.setdefault("JARVIS_LLM", "qwen3.5:2b")     # the bar's own brain: two would push each other off the card
else:
    threading.Thread(target=open_face_when_ready, daemon=True).start()
os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
log = open(os.path.join(HERE, "logs", "jarvis.log"), "a", buffering=1, encoding="utf-8")
sys.stdout = sys.stderr = log
sys.argv = [os.path.join(HERE, "jarvis.py")]
runpy.run_path(sys.argv[0], run_name="__main__")
