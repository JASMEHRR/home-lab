"""
What Jarvis does on the laptop at once, without the mouse and without a model: programs, folders, windows, tabs,
buttons by their name, exact volume, battery, screenshots. Everything here answers with what really happened.
"""
import ctypes
import difflib
import glob
import json
import os
import re
import subprocess
import threading
import time

import pc

NO_WINDOW = 0x08000000
OURS = {"python.exe", "pythonw.exe", "localdive.exe", "textinputhost.exe"}      # his own caption is never "this window"
FOLDERS = {"downloads": "shell:Downloads", "documents": "shell:Personal", "desktop": "shell:Desktop",
           "pictures": "shell:My Pictures", "videos": "shell:My Video", "music folder": "shell:My Music",
           "recycle bin": "shell:RecycleBinFolder", "this pc": "shell:MyComputerFolder"}
PAGES = {"wifi": "network-wifi", "wi fi": "network-wifi", "bluetooth": "bluetooth", "display": "display",
         "sound": "sound", "battery": "batterysaver", "dark mode": "colors", "night light": "nightlight",
         "airplane mode": "network-airplanemode", "windows update": "windowsupdate", "apps": "appsfeatures"}
# A click on one of these can't be taken back, so the screen part does it: that one asks first.
CAREFUL = re.compile(r"(?i)\b(delete|remove|erase|buy|pay|purchase|order|checkout|send|submit|post|publish|share|transfer"
                     r"|confirm|accept|agree|allow|install|uninstall|format|reset|sign out|log ?out|unsubscribe|cancel)\b")

_apps, _apps_at, _apps_lock = {}, 0.0, threading.Lock()


# ---- opening ----

def load_apps():
    """The programs in the Start menu: {name: id}. Windows needs about 4 seconds for the list, so it is kept."""
    global _apps, _apps_at
    with _apps_lock:
        if _apps and time.time() - _apps_at < 600:
            return _apps
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json @(Get-StartApps)"],
                                 capture_output=True, encoding="utf-8", timeout=30, creationflags=NO_WINDOW).stdout
            found = {a["Name"].lower(): a["AppID"] for a in json.loads(out)}
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            found = {}
        # some entries are only links to a website, or remove the program
        for tool in glob.glob(r"D:\Apps\blender-*\blender.exe"):         # unpacked, so not in the Start menu
            found.setdefault("blender", tool)
        _apps = {n: i for n, i in found.items() if not i.startswith("http") and "uninstall" not in n} or _apps
        _apps_at = time.time()
        return _apps


def find_app(name):
    """The Start menu id of the program he means, or None."""
    name, known = plain(name), {plain(n): i for n, i in load_apps().items()}
    name = {"vs code": "visual studio code", "chrome": "google chrome", "edge": "microsoft edge"}.get(name, name)
    if name in known:
        return known[name]
    whole = [n for n in known if name and set(name.split()) <= set(n.split())]
    if whole:
        return known[min(whole, key=len)]
    near = difflib.get_close_matches(name, known, n=1, cutoff=0.84)
    return known[near[0]] if near else None


def knows(name):
    """Can he open this at once? Also True for a short name that he would look up instead."""
    name, _ = where(name)
    return bool(name in pc.APPS or name in pc.SITES or re.sub(r" folder$", "", name) in FOLDERS or _page(name) or find_app(name)
                or (len(name.split()) <= 3 and not re.search(
                    r"\b(this|that|it|first|second|third|last|next|new|file|folder|tab|email|mail|link|result|video|menu"
                    r"|page|window|message|chat|picture|photo|document|and)\b", name)))


def where(name):
    """("spotify", "chrome") from "spotify in chrome"."""
    m = re.match(r"^(.+?),? (?:in|on|using|with) (?:the |my )?(" + "|".join(pc.BROWSERS) + r")$", name.lower().strip())
    return (m.group(1), m.group(2)) if m else (name.lower().strip(), "")


def open_it(name):
    """Opens a program, website, folder or settings page. "" when it did, else the line to say."""
    name, browser = where(name)
    folder = re.sub(r" folder$", "", name)
    if browser and name in pc.SITES:
        pc.go(pc.SITES[name], browser)
    elif _page(name):
        os.startfile("ms-settings:" + _page(name))
    elif folder in FOLDERS:
        os.startfile(FOLDERS[folder])
    elif not browser and find_app(name):
        program = find_app(name)
        os.startfile(program if os.path.isfile(program) else "shell:AppsFolder\\" + program)
    elif not pc.open_thing(name):
        pc.search(name)
        return "I don't have that one, sir. I searched for it."
    return ""


def _page(name):
    return PAGES.get(re.sub(r"^(?:the )?|(?: settings?)$", "", name)) if "setting" in name or name in ("bluetooth", "windows update") else None


# ---- windows and tabs ----

def front():
    """The window he looks at: (handle, program, title), or None."""
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    first = user.GetForegroundWindow()
    shown = [w for w in pc._windows() if w[1] not in OURS and w[2] != "Program Manager"]
    return next((w for w in shown if w[0] == first), None) or next(
        (w for w in shown if not user.IsIconic(ctypes.c_void_p(w[0]))), None)


def show(handle):
    """Brings a window to the front. Windows only lets a program do that right after a key was pressed."""
    user = ctypes.WinDLL("user32")
    if user.IsIconic(ctypes.c_void_p(handle)):
        user.ShowWindow(ctypes.c_void_p(handle), 9)
    press("alt")
    user.SetForegroundWindow(ctypes.c_void_p(handle))
    time.sleep(0.2)
    return front() is not None and front()[0] == handle


KEYS = {"alt": 0x12, "ctrl": 0x11, "shift": 0x10, "win": 0x5B, "tab": 0x09, "t": 0x54, "w": 0x57, "f11": 0x7A,
        "print": 0x2C, "d": 0x44}


def press(*names):
    codes = [KEYS[n] for n in names]
    for code in codes:
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)


def window(what):
    """minimize, maximize, close, desktop or switch. "" when it was done, else the line to say."""
    if what == "desktop":
        press("win", "d")
        return ""
    if what == "switch":
        press("alt", "tab")
        return ""
    now = front()
    if now is None:
        return "No window is open, sir."
    user, handle = ctypes.windll.user32, ctypes.c_void_p(now[0])
    if what == "close":
        user.PostMessageW(handle, 0x0010, 0, 0)
    else:
        user.ShowWindowAsync(handle, {"minimize": 6, "maximize": 3, "restore": 9}[what])
    return ""


TAB_KEYS = {"next": ("ctrl", "tab"), "previous": ("ctrl", "shift", "tab"), "new": ("ctrl", "t"),
            "close": ("ctrl", "w"), "reopen": ("ctrl", "shift", "t")}


def tab(what):
    """Tabs of the browser in front, or of the one that was used last."""
    now = front()
    if now is None or now[1] not in pc.BROWSERS.values():
        now = next((w for w in pc._windows() if w[1] in pc.BROWSERS.values()), None)
        if now is None:
            return "No browser is open, sir."
        if not show(now[0]):
            return "I couldn't get to the browser, sir."
    press(*TAB_KEYS[what])
    return ""


def switch_to(name):
    """Brings an open program or browser tab to the front."""
    found = _open_windows(name)
    if found:
        return "" if show(found[0][0]) else "I couldn't bring it to the front, sir."
    return "" if _tab(name, "select") else "It isn't open, sir."


def close(name):
    """Closes a program by name, else the browser tab with that name."""
    if pc.close_thing(name):
        return ""
    found = _open_windows(name)
    for handle, _, _ in found:
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(handle), 0x0010, 0, 0)
    return "" if found or _tab(name, "close") else "It isn't open, sir."


def _open_windows(name):
    """Windows of the program with that name. A browser window counts by its program, never by the page it shows."""
    name = plain(name)
    exe = pc.PROGRAMS.get(name)
    found = []
    for w in pc._windows():
        if w[1] in OURS or w[2] == "Program Manager":
            continue
        program = plain(w[1].removesuffix(".exe"))
        titled = plain(w[2].rsplit(" - ", 1)[-1]) if w[1] not in pc.BROWSERS.values() else ""
        if w[1] == exe or name in (program, titled):
            found.append(w)
    return found


# ---- buttons by their name ----

BUTTON, CHECK, COMBO, EDIT, LINK, ITEM, MENU, RADIO, TAB, SPLIT = 50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50031
CAN_BE_CLICKED = (BUTTON, CHECK, COMBO, EDIT, LINK, ITEM, MENU, RADIO, TAB, SPLIT)
NAME, KIND, ENABLED, OFFSCREEN, SUBTREE = 30005, 30003, 30010, 30022, 4


def plain(text):
    return " ".join(re.sub(r"[^\w ]", " ", str(text).lower()).split())


def likeness(asked, name):
    """0 to 1. Speech is written down roughly ("rest over pages"), so the letters count, not only the words."""
    asked, name = plain(asked), plain(name)
    if not asked or not name:
        return 0.0
    if asked == name:
        return 1.0
    if set(asked.split()) <= set(name.split()):
        return 0.95 - min(0.1, (len(name) - len(asked)) / 400)
    return min(0.9, difflib.SequenceMatcher(None, asked.replace(" ", ""), name.replace(" ", "")).ratio())


def _uia():
    import comtypes
    import comtypes.client
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:                                        # this thread is set up already
        pass
    lib = comtypes.client.GetModule("UIAutomationCore.dll")
    return comtypes.COMError, lib, comtypes.client.CreateObject(lib.CUIAutomation, interface=lib.IUIAutomation)


def _things(uia, handle, kinds):
    """(name, kind, seen, element) of everything of these kinds in a window."""
    cache = uia.CreateCacheRequest()
    for prop in (NAME, KIND, ENABLED, OFFSCREEN):
        cache.AddProperty(prop)
    wanted = uia.CreatePropertyCondition(KIND, kinds[0])
    for kind in kinds[1:]:
        wanted = uia.CreateOrCondition(wanted, uia.CreatePropertyCondition(KIND, kind))
    found = uia.ElementFromHandle(handle).FindAllBuildCache(SUBTREE, wanted, cache)
    for i in range(found.Length):
        e = found.GetElement(i)
        if e.CachedName and e.CachedIsEnabled:
            yield e.CachedName, e.CachedControlType, not e.CachedIsOffscreen, e


def _use(lib, element, error):
    """Does what a click would do. True when the control took it."""
    if element.CachedControlType == EDIT:
        element.SetFocus()
        return True
    for number, kind, act in ((10000, lib.IUIAutomationInvokePattern, "Invoke"),
                              (10010, lib.IUIAutomationSelectionItemPattern, "Select"),
                              (10015, lib.IUIAutomationTogglePattern, "Toggle"),
                              (10005, lib.IUIAutomationExpandCollapsePattern, "Expand"),
                              (10018, lib.IUIAutomationLegacyIAccessiblePattern, "DoDefaultAction")):
        try:
            pattern = element.GetCurrentPattern(number)
            if pattern:
                getattr(pattern.QueryInterface(kind), act)()
                return True
        except error:
            continue
    return False


def click(asked, program="", seconds=3.0):
    """Clicks the button, link or field with that name in the window in front (or in that browser).
    Returns its name, or None: then nothing fits, or it is something to be careful with."""
    asked = re.sub(r"(?i)^(?:the |on )+|(?: button| link| tab| option| icon)$", "", asked.strip())
    if CAREFUL.search(asked):
        return None
    now = front()
    exe = pc.BROWSERS.get(program) or (now and now[1])
    if not exe:
        return None
    error, lib, uia = _uia()
    end, sure = time.time() + seconds, 0.99 if exe in pc.BROWSERS.values() else 0.8
    while True:
        best = (0.0, None, None)
        for handle, _, title in [w for w in pc._windows() if w[1] == exe][:4]:
            about = likeness(asked, title)                 # a small question such as "Restore pages?"
            try:
                for name, kind, seen, element in _things(uia, handle, CAN_BE_CLICKED):
                    score = likeness(asked, name)
                    if about >= 0.8 and kind == BUTTON and likeness(asked.split()[0], name.split()[0]) >= 0.6:
                        score = max(score, 0.97)
                    score -= 0 if seen else 0.1
                    if score > best[0]:
                        best = (score, name, element)
            except error:                                  # the window changed or closed while it was read
                continue
        if best[0] >= sure:
            return best[1] if not CAREFUL.search(best[1]) and _use(lib, best[2], error) else None
        if time.time() >= end:
            return None
        time.sleep(0.4)                                    # a browser shows its page only after the first look, so
        sure = 0.8                                         # until then only the exact name will do


def _tab(name, what):
    """Selects or closes the browser tab with that name."""
    error, lib, uia = _uia()
    for handle, exe, _ in pc._windows():
        if exe not in pc.BROWSERS.values():
            continue
        try:
            for title, _, _, element in _things(uia, handle, (TAB,)):
                words = set(plain(name).split())
                if not words or not words <= set(plain(title).split()):      # whole words: "up" is not in "Setup"
                    continue
                if what == "select":
                    return _use(lib, element, error) and show(handle)
                for part, _, _, button in _in(uia, element):
                    if part.lower().startswith("close"):
                        return _use(lib, button, error)
        except error:
            continue
    return False


def _in(uia, element):
    cache = uia.CreateCacheRequest()
    for prop in (NAME, KIND):
        cache.AddProperty(prop)
    found = element.FindAllBuildCache(SUBTREE, uia.CreatePropertyCondition(KIND, BUTTON), cache)
    return [(found.GetElement(i).CachedName or "", BUTTON, True, found.GetElement(i)) for i in range(found.Length)]


# ---- sound, battery, the rest ----

def sound(level=None, mute=None):
    """The laptop's volume, 0 to 100, and whether it is muted. Without values it only answers. (level, muted)"""
    from ctypes import POINTER, c_float, c_int, c_uint, c_void_p
    import comtypes
    import comtypes.client
    from comtypes import COMMETHOD, GUID, HRESULT

    class Volume(comtypes.IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [COMMETHOD([], HRESULT, n) for n in ("RegisterControlChangeNotify", "UnregisterControlChangeNotify", "GetChannelCount",
                                                         "SetMasterVolumeLevel")] + [
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], c_void_p)),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel"),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float)))] + [
            COMMETHOD([], HRESULT, n) for n in ("SetChannelVolumeLevel", "SetChannelVolumeLevelScalar", "GetChannelVolumeLevel",
                                                "GetChannelVolumeLevelScalar")] + [
            COMMETHOD([], HRESULT, "SetMute", (["in"], c_int), (["in"], c_void_p)),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int)))]

    class Device(comtypes.IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], c_uint), (["in"], c_void_p),
                               (["out"], POINTER(POINTER(Volume))))]

    class Devices(comtypes.IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints"),
                     COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint), (["in"], c_uint),
                               (["out"], POINTER(POINTER(Device))))]
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass
    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Devices, 23)
    speaker = devices.GetDefaultAudioEndpoint(0, 1).Activate(Volume._iid_, 23, None)
    if level is not None:
        speaker.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
    if mute is not None:
        speaker.SetMute(int(mute), None)
    return round(speaker.GetMasterVolumeLevelScalar() * 100), bool(speaker.GetMute())


def battery():
    class Power(ctypes.Structure):
        _fields_ = [("plugged", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    power = Power()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)) or power.percent > 100:
        return "I can't read the battery, sir."
    return f"{power.percent} percent, {'plugged in' if power.plugged == 1 else 'on battery'}."


def laptop(what):
    """lock or screenshot (Windows saves it in Pictures, Screenshots)."""
    if what == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif what == "screenshot":
        press("win", "print")
    return ""
