"""
Plays a song on the Spotify website. The app is not on this laptop, and the website has no address that starts
a song, so this opens the search and presses the first song's own play button through Windows' accessibility
interface. The mouse is not used.
"""
import time
import urllib.parse

import pc

BUTTON, CONTROL_TYPE, INVOKE = 50000, 30003, 10000    # numbers from Windows' UIAutomationClient.h
SUBTREE, CHILDREN = 4, 2
BROWSER_CLASSES = ("Chrome_WidgetWin_1", "MozillaWindowClass")
SIGNED_OUT = "I opened it on Spotify, sir, but it didn't start. Check that you are signed in there."


def play(query):
    """"" when music plays, else the line to say."""
    before = pc.media("title")
    pc.go("https://open.spotify.com/search/" + urllib.parse.quote(query, safe="") + "/tracks")
    if not press_play():
        return "I opened Spotify, sir, but I couldn't find that song."
    return "" if started(before, 9) else SIGNED_OUT


def started(before, seconds):
    """Waits until something new plays. The same song again counts when it still plays at the end."""
    end, now = time.time() + seconds, ""
    while time.time() < end:
        time.sleep(0.6)
        now = pc.media("title")
        if now and now != before:
            return True
    return bool(now)


def press_play(seconds=20.0, title="Spotify", starts=("Play ",), has=" by "):
    """Presses the first "Play <song> by <artist>" on the page. The name of it, or None."""
    import comtypes
    import comtypes.client
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:                                        # this thread is set up already
        pass
    lib = comtypes.client.GetModule("UIAutomationCore.dll")
    uia = comtypes.client.CreateObject(lib.CUIAutomation, interface=lib.IUIAutomation)
    buttons = uia.CreatePropertyCondition(CONTROL_TYPE, BUTTON)
    end = time.time() + seconds
    while time.time() < end:
        for window in _each(uia.GetRootElement().FindAll(CHILDREN, uia.CreateTrueCondition())):
            try:
                if window.CurrentClassName not in BROWSER_CLASSES or title not in (window.CurrentName or ""):
                    continue
                for button in _each(window.FindAll(SUBTREE, buttons)):
                    name = button.CurrentName or ""
                    if name.startswith(starts) and has in name:
                        button.GetCurrentPattern(INVOKE).QueryInterface(lib.IUIAutomationInvokePattern).Invoke()
                        return name[5:]
            except comtypes.COMError:                      # the page changed while it was read
                continue
        time.sleep(0.5)
    return None


def _each(found):
    return (found.GetElement(i) for i in range(found.Length))
