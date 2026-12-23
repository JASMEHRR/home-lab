"""
Laptop controls Jarvis can use: media keys (play/pause, next, previous), volume, mute, and opening
sites or apps. Media keys work with whatever is playing (Spotify, YouTube in Chrome, etc.).
"""
import ctypes
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
import webbrowser

VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2,
      "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}
SITES = {"youtube": "https://www.youtube.com", "spotify": "https://open.spotify.com",
         "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "netflix": "https://www.netflix.com", "whatsapp": "https://web.whatsapp.com",
         "calendar": "https://calendar.google.com", "maps": "https://maps.google.com",
         "github": "https://github.com", "ascend": "https://ascend-delta-sage.vercel.app"}
APPS = {"spotify": "spotify:", "calculator": "calc.exe", "notepad": "notepad.exe",
        "file explorer": "explorer.exe", "explorer": "explorer.exe", "settings": "ms-settings:",
        "camera": "microsoft.windows.camera:"}


def key(name, times=1):
    code = VK[name]
    for _ in range(times):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
        time.sleep(0.03)


def media(what):
    """pause, play, toggle, next, previous or stop. True when a program did it, False when nothing was playing."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media.ps1")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Do", what],
                             capture_output=True, text=True, timeout=12, creationflags=0x08000000)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.stdout.strip() == "ok"


def volume(direction, steps=5):
    """Each step is 2% in Windows."""
    key("volume_up" if direction == "up" else "volume_down", steps)


def open_thing(name):
    """Opens a known app, else a known site. Returns True if it knew the name."""
    name = name.lower().strip()
    if name in APPS:
        try:
            os.startfile(APPS[name])
            return True
        except OSError:
            pass
    if name in SITES:
        webbrowser.open(SITES[name])
        return True
    return False


def search(query):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))


def first_video(query):
    """The first video YouTube finds, or None. It is the same page the browser would open."""
    url = "https://www.youtube.com/results?hl=en&search_query=" + urllib.parse.quote(query)
    try:
        page = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        with urllib.request.urlopen(page, timeout=5) as r:
            found = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', r.read(4_000_000).decode("utf-8", "replace"))
        return found and found.group(1)
    except (OSError, ValueError):
        return None


def search_youtube(query):
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))


def play_on_youtube(query):
    """Starts the first video. Without one, the list of results opens."""
    video = first_video(query)
    if video:
        webbrowser.open(f"https://www.youtube.com/watch?v={video}")
    else:
        search_youtube(query)
