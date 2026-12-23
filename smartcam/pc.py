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
         "github": "https://github.com", "ascend": "https://ascend-delta-sage.vercel.app",
         "chatgpt": "https://chatgpt.com", "chat gpt": "https://chatgpt.com", "claude ai": "https://claude.ai",
         "gemini": "https://gemini.google.com", "google drive": "https://drive.google.com", "drive": "https://drive.google.com",
         "google docs": "https://docs.google.com", "google sheets": "https://sheets.google.com",
         "google photos": "https://photos.google.com", "google meet": "https://meet.google.com",
         "linkedin": "https://www.linkedin.com", "instagram": "https://www.instagram.com",
         "facebook": "https://www.facebook.com", "twitter": "https://x.com", "x": "https://x.com",
         "reddit": "https://www.reddit.com", "pinterest": "https://www.pinterest.com", "twitch": "https://www.twitch.tv",
         "telegram": "https://web.telegram.org", "discord": "https://discord.com/app",
         "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "swiggy": "https://www.swiggy.com",
         "zomato": "https://www.zomato.com", "hotstar": "https://www.hotstar.com", "prime video": "https://www.primevideo.com",
         "canva": "https://www.canva.com", "notion": "https://www.notion.so", "figma": "https://www.figma.com",
         "wikipedia": "https://en.wikipedia.org", "fancode": "https://www.fancode.com"}
APPS = {"spotify": "spotify:", "calculator": "calc.exe", "notepad": "notepad.exe",
        "file explorer": "explorer.exe", "explorer": "explorer.exe", "settings": "ms-settings:",
        "camera": "microsoft.windows.camera:"}


BROWSERS = {"edge": "msedge.exe", "microsoft edge": "msedge.exe", "chrome": "chrome.exe", "google chrome": "chrome.exe",
            "brave": "brave.exe", "arc": "arc.exe", "firefox": "firefox.exe"}
PROGRAMS = {**BROWSERS, "notepad": "notepad.exe", "word": "winword.exe", "excel": "excel.exe",
            "powerpoint": "powerpnt.exe", "discord": "discord.exe", "file explorer": "explorer.exe", "vlc": "vlc.exe"}
BY_TITLE = {"calculator": "Calculator", "settings": "Settings", "camera": "Camera"}   # Windows runs these in a frame


def _windows():
    """The visible windows with a title, the front one first: (handle, program, title)."""
    from ctypes import wintypes
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        title = ctypes.create_unicode_buffer(300)
        if user.IsWindowVisible(wintypes.HWND(handle)) and user.GetWindowTextW(wintypes.HWND(handle), title, 300):
            number = wintypes.DWORD()
            user.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(number))
            process, path, size = kernel.OpenProcess(0x1000, False, number.value), "", wintypes.DWORD(600)
            if process:
                name = ctypes.create_unicode_buffer(600)
                if kernel.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)):
                    path = name.value
                kernel.CloseHandle(process)
            found.append((handle, os.path.basename(path).lower(), title.value))
        return True
    user.EnumWindows(each, 0)
    return found


def close_thing(name):
    """Asks a program to close, like the X in its corner, so unsaved work is still asked about.
    "browser" is the browser window in front. How many windows were asked."""
    name = name.lower().strip()
    if name in ("browser", "web browser"):
        chosen = [w for w in _windows() if w[1] in BROWSERS.values()][:1]
    elif name in BY_TITLE:
        chosen = [w for w in _windows() if w[1] == "applicationframehost.exe" and w[2] == BY_TITLE[name]]
    else:
        chosen = [w for w in _windows() if w[1] == PROGRAMS.get(name) and w[2] != "Program Manager"]
    for handle, _, _ in chosen:
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(handle), 0x0010, 0, 0)      # WM_CLOSE
    return len(chosen)


def key(name, times=1):
    code = VK[name]
    for _ in range(times):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
        time.sleep(0.03)


def media(what):
    """pause, play, toggle, next, previous or stop. True when a program did it, False when nothing was playing.
    title: what plays right now, "" when nothing does."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media.ps1")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Do", what],
                             capture_output=True, text=True, timeout=12, creationflags=0x08000000)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.stdout.strip() if what == "title" else out.stdout.strip() == "ok"


def volume(direction, steps=5):
    """Each step is 2% in Windows."""
    key("volume_up" if direction == "up" else "volume_down", steps)


def go(url, browser="chrome"):
    """Opens a page in Chrome, the browser he uses (Windows' own setting still says Edge), else in the default one."""
    try:
        os.startfile(BROWSERS[browser], arguments=url)
    except OSError:
        webbrowser.open(url)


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
        go(SITES[name])
        return True
    return False


def search(query):
    go("https://www.google.com/search?q=" + urllib.parse.quote(query))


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
    go("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))


def play_on_youtube(query):
    """Starts the first video. Without one, the list of results opens."""
    video = first_video(query)
    if video:
        import spotify
        before = media("title")
        go(f"https://www.youtube.com/watch?v={video}")
        if not spotify.started(before, 6):                 # the browser held it back: press its play button
            spotify.press_play(5, "YouTube", ("Play (", "Play keyboard"), "")
    else:
        search_youtube(query)
