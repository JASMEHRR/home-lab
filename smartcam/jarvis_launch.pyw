"""
Starts Jarvis in the background with no console window (run with pythonw).
Jarvis keeps listening when his face window is closed; saying "Jarvis" brings the face back.
If Jarvis is already running, this just opens his face.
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


def running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", 8770)) == 0


if running():
    subprocess.Popen([CHROME, f"--app={URL}", "--new-window"])
    sys.exit()

sys.path.insert(0, LIBS)
os.environ["PYTHONPATH"] = LIBS


def open_face_when_ready():
    """Waits for Jarvis's face server, then opens the face window (the same way the shortcut does)."""
    import time
    for _ in range(360):                              # up to 3 minutes while the models load
        if running():
            subprocess.Popen([CHROME, f"--app={URL}", "--new-window"])
            return
        time.sleep(0.5)


import threading  # noqa: E402
threading.Thread(target=open_face_when_ready, daemon=True).start()
os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
log = open(os.path.join(HERE, "logs", "jarvis.log"), "a", buffering=1, encoding="utf-8")
sys.stdout = sys.stderr = log
sys.argv = [os.path.join(HERE, "jarvis.py")]
runpy.run_path(sys.argv[0], run_name="__main__")
