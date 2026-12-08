"""Laptop speaker volume and mute, for the phone page."""
import comtypes
from pycaw.pycaw import AudioUtilities


def _ep():
    comtypes.CoInitialize()                       # each web request runs on its own thread
    return AudioUtilities.GetSpeakers().EndpointVolume


def get():
    try:
        v = _ep()
        return {"level": round(v.GetMasterVolumeLevelScalar() * 100), "muted": bool(v.GetMute())}
    except Exception:
        return None


def set_level(level):
    v = _ep()
    v.SetMasterVolumeLevelScalar(max(0, min(100, int(level))) / 100, None)
    if level > 0:
        v.SetMute(0, None)


def set_mute(on):
    _ep().SetMute(1 if on else 0, None)
