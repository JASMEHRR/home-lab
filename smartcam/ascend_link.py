"""
Links Jarvis to the Home page in Ascend, so he can be used from anywhere (not just this Wi-Fi).

Every few seconds this calls Ascend's /api/home/sync over HTTPS with the private key in .env
(ASCEND_HOME_KEY; Ascend keeps only its SHA-256). It sends what Jarvis is doing (and the CCTV picture
while CCTV is on and the page is open) and gets back what was asked on the page. Nothing listens on
this laptop for it, so the college Wi-Fi blocking incoming connections does not matter.
Fast (every second) while the Home page is open, every 12 s otherwise.
"""
import base64
import json
import threading
import time
import urllib.request

import effects
import face
import lights
import tunnel

URL = "https://ascend-delta-sage.vercel.app/api/home/sync"
FAST, SLOW = 1.0, 12.0
MAX_FEED = 190_000


def small_feed(data_url):
    """The CCTV picture, shrunk if needed so it fits in one Firestore document."""
    if not data_url or len(data_url) <= MAX_FEED:
        return data_url or ""
    try:
        import cv2
        import numpy as np
        raw = base64.b64decode(data_url.split(",", 1)[1])
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        img = cv2.resize(img, (480, int(h * 480 / w)))
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 60])
        out = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()
        return out if ok and len(out) <= MAX_FEED else ""
    except Exception:
        return ""


def post(key, body):
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "X-Home-Key": key}
    try:
        import niquests                  # gets through the college Wi-Fi more often than urllib
        r = niquests.post(URL, data=data, headers=headers, timeout=15)
        return r.json() if r.status_code == 200 else None
    except ImportError:
        req = urllib.request.Request(URL, data, headers)
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)


def state():
    feed_fresh = time.time() - face.LAST_FEED["at"] < 4
    last = face._last
    try:
        mics = face.MICS["list"]()
    except Exception:
        mics = []
    return {
        "state": last.get("state", ""), "text": last.get("text", ""),
        "cctv": bool(feed_fresh), "lightFx": effects.fx_enabled(), "cams": face.cctv_cams(), "phoneLink": tunnel.link(), "caption": face.LAST_FEED["caption"] if feed_fresh else "", "mics": mics,
    }, (face.LAST_FEED["image"] if feed_fresh else None)


def loop(key):
    viewing = False
    while True:
        try:
            st, feed = state()
            body = {"state": st}
            if viewing and feed:
                body["feed"] = small_feed(feed)
            res = post(key, body) or {}
            viewing = bool(res.get("viewing"))
            for c in res.get("cmds", []):
                if c.get("kind") == "mic":
                    face.MICS["set"](str(c.get("name", "")), bool(c.get("on")))
                elif c.get("text"):
                    face.run_text(c["text"])
        except Exception as e:
            print("Ascend link:", type(e).__name__, str(e)[:120], flush=True)
            viewing = False
        time.sleep(FAST if viewing else SLOW)


def start():
    key = lights.read_env().get("ASCEND_HOME_KEY")
    if not key:
        print("Ascend link off: no ASCEND_HOME_KEY in .env", flush=True)
        return
    threading.Thread(target=loop, args=(key,), daemon=True).start()
    print("Ascend link: on (Home page in Ascend)", flush=True)
