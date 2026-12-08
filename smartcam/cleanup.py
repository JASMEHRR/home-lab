r"""
Deletes videos older than 3 days from captures\cctv and captures, every 6 hours while Jarvis runs.

To keep a video forever, mark it either way:
  - move it into captures\cctv\keep  (that folder is never touched), or
  - put "keep" anywhere in its file name, e.g. cctv_20261208_151509_laptop_part01_keep.mp4
Only .mp4 files directly in captures\cctv or captures are ever deleted (no subfolders, no pictures).
"""
import os
import threading
import time

CCTV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "captures", "cctv")
CAPTURES = os.path.dirname(CCTV)
MAX_AGE_DAYS = 3


def clean(now=None):
    now = now or time.time()
    gone = 0
    os.makedirs(os.path.join(CCTV, "keep"), exist_ok=True)
    for folder in (CCTV, CAPTURES):
        gone += clean_folder(folder, now)
    return gone


def clean_folder(folder, now):
    gone = 0
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not name.lower().endswith(".mp4") or "keep" in name.lower() or not os.path.isfile(path):
            continue
        if now - os.path.getmtime(path) > MAX_AGE_DAYS * 86400:
            try:
                os.remove(path)
                gone += 1
            except OSError:
                pass                                 # still being written or open somewhere: next round
    return gone


def start():
    def loop():
        while True:
            try:
                n = clean()
                if n:
                    print(f"Cleanup: deleted {n} CCTV videos older than {MAX_AGE_DAYS} days", flush=True)
            except OSError as e:
                print("Cleanup:", e, flush=True)
            time.sleep(6 * 3600)
    threading.Thread(target=loop, daemon=True).start()
