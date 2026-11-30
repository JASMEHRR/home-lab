"""
Runs Alexa routines on the Echo through the Voice Monkey skill (works from any Wi-Fi).

In smartcam/.env:
  VOICEMONKEY_TOKEN=...            (Voice Monkey dashboard > API)
  ECHO_WELCOME=welcome-monkey      (one line per scene you want; the value is the Voice Monkey trigger ID)
  ECHO_PARTY=party-monkey
Scenes: welcome, focus, warm, dim, party, chill, off. Scenes without a line do nothing on the Echo.

Run `py smartcam/echo.py welcome` to test one.
"""
import sys
import threading
import time
import urllib.parse
import urllib.request

from lights import read_env

API = "https://api-v2.voicemonkey.io/trigger"
SAY_API = "https://api-v3.voicemonkey.io/announce"   # Voice Monkey v3
JARVIS_SPEAKER = "jarvis-cj8nk"     # the JARVIS speaker in Voice Monkey (override with ECHO_SPEAKER in .env)
JARVIS_VOICE = "Matthew"             # US male Alexa voice: quickest and most natural (picked 2026-11-30)
JARVIS_RATE = "110%"                 # speaking speed (set 2026-11-30). Works as a bare <prosody> tag; a <speak> wrapper breaks the Echo.
CHARS_PER_SECOND = 16.5              # Matthew at 110%, used to time the light flicker


def speech_text(text, env):
    from xml.sax.saxutils import escape
    text = escape(text)                  # answers are free text: & < > would break the tag
    return f'<prosody rate="{env.get("ECHO_RATE", JARVIS_RATE)}" volume="x-loud">{text}</prosody>'


def speak_seconds(text):
    return len(text) / CHARS_PER_SECOND


def say(text, on_fail=None):
    """Speaks text on the Echo in the Jarvis voice, in the background. False if no token is set.
    on_fail() runs if the Echo cannot be reached (for example a network that blocks Voice Monkey)."""
    env = read_env()
    token = env.get("VOICEMONKEY_TOKEN")
    if not token:
        return False
    url = SAY_API + "?" + urllib.parse.urlencode({
        "token": token, "device": env.get("ECHO_SPEAKER", JARVIS_SPEAKER),
        "speech": speech_text(text, env),
        "voice": env.get("ECHO_VOICE", JARVIS_VOICE)})

    def send():
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                r.read()
        except Exception as e:
            print(time.strftime("%H:%M:%S"), f"echo error (say): {type(e).__name__}", flush=True)
            if on_fail:
                on_fail()

    threading.Thread(target=send, daemon=True).start()
    return True


_http = None


def warm_up():
    """Opens the Voice Monkey connection ahead of time (the first one takes ~2 s, later ones ~0.25 s).
    Call it at start and every minute or so."""
    global _http
    import niquests
    if _http is None:
        _http = niquests.Session()
    try:
        _http.get("https://api-v3.voicemonkey.io/", timeout=10)
    except Exception:
        _http = None


def say_now(text):
    """Asks the Echo to speak text in the Jarvis voice and waits for Voice Monkey's answer.
    Uses niquests because some networks (college Wi-Fi) cut plain Python connections to Voice Monkey.
    Returns True if Voice Monkey accepted it."""
    env = read_env()
    token = env.get("VOICEMONKEY_TOKEN")
    if not token:
        return False
    global _http
    import niquests
    params = {"token": token, "device": env.get("ECHO_SPEAKER", JARVIS_SPEAKER),
              "speech": speech_text(text, env), "voice": env.get("ECHO_VOICE", JARVIS_VOICE)}
    # College Wi-Fi cuts about half of new connections instantly (SSLError in ~0.05 s), so retry at once.
    for attempt in range(4):
        if _http is None:
            _http = niquests.Session()       # reused, so later requests skip the connection setup
        try:
            r = _http.get(SAY_API, timeout=(3, 12), params=params)
            if r.status_code == 200:
                return True
            print(time.strftime("%H:%M:%S"), f"echo refused: {r.status_code} {r.text[:120]}", flush=True)
            return False
        except Exception as e:
            name = type(e).__name__
            if "ReadTimeout" in name:  # request went out, Voice Monkey is just slow: the Echo will still speak it
                return True
            print(time.strftime("%H:%M:%S"), f"echo error: {name} (try {attempt + 1})", flush=True)
            _http = None
    return False


def trigger_url(env, scene):
    token, device = env.get("VOICEMONKEY_TOKEN"), env.get("ECHO_" + scene.upper())
    if not token or not device:
        return None
    return API + "?" + urllib.parse.urlencode({"token": token, "device": device})


def fire(scene):
    """Sends the routine for this scene in the background. Returns False if the scene has no routine set."""
    url = trigger_url(read_env(), scene)
    if not url:
        return False

    def send():
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                r.read()
        except Exception as e:
            print(time.strftime("%H:%M:%S"), f"echo error ({scene}): {type(e).__name__}", flush=True)

    threading.Thread(target=send, daemon=True).start()
    return True


if __name__ == "__main__":
    scene = sys.argv[1] if len(sys.argv) > 1 else "welcome"
    url = trigger_url(read_env(), scene)
    if not url:
        sys.exit(f"Add VOICEMONKEY_TOKEN and ECHO_{scene.upper()} to smartcam/.env first")
    with urllib.request.urlopen(url, timeout=8) as r:
        print("Echo:", r.status, r.read()[:200].decode(errors="replace"))
