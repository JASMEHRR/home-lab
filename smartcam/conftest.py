"""Tests never touch the real laptop: nothing is opened, pressed, closed or paused, whatever the code calls."""
import ctypes
import os
import sys
import webbrowser

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pc          # noqa: E402


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """What would have been opened, in order."""
    seen = []
    monkeypatch.setattr(os, "startfile", lambda what, *a, arguments="", **k: seen.append(arguments or what))
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: seen.append(url))
    monkeypatch.setattr(pc, "media", lambda what: "" if what == "title" else False)
    for name in ("keybd_event", "mouse_event", "PostMessageW", "ShowWindow", "ShowWindowAsync", "SetForegroundWindow",
                 "LockWorkStation"):
        monkeypatch.setattr(ctypes.windll.user32, name, lambda *a: 0)
    return seen
