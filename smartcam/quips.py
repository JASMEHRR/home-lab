"""
Jarvis's fixed lines: short and plain, no jokes (JasMehr asked for that on 23 Dec 2026).
Every line is recorded by George: after a change run record_lines.py in D:/Apps/localdive.
"""
import random
import string

QUIPS = {
    "off": ["Lights off, sir."],
    "on": ["Lights on, sir."],
    "colour": ["{arg}."],
    "mode": ["{arg} mode."],
    "brightness": ["Brightness {arg} percent."],
    "brighter": ["Brighter."],
    "dimmer": ["Dimmed."],
    "music_on": ["Music mode on."],
    "music_off": ["Music mode off."],
    "media_pause": ["Paused."],
    "media_play": ["Playing."],
    "media_next": ["Next one."],
    "media_previous": ["Going back."],
    "volume_up": ["Louder."],
    "volume_down": ["Quieter."],
    "volume_mute": ["Muted."],
    "open": ["Opening {arg}."],
    # Without the searched words: these lines are recorded, so he answers at once.
    "search": ["Searching, sir."],
    "youtube": ["Playing it on YouTube."],
    "spotify": ["Playing it on Spotify."],
    "close": ["Closed."],
    "youtube_search": ["Here is what YouTube has, sir."],
    "default": ["{arg} is the new default, sir."],
    "leaving": ["Lights off. See you later, sir."],
}

GREETINGS = ["Welcome back, sir. Lights are on."]
GREETINGS_NO_LIGHTS = ["Welcome back, sir."]
GREETINGS_ALREADY = ["Welcome back, sir."]


class Done(str):
    """Said when an order was carried out. The small caption shows it; there is no need to say it aloud."""


def line(action, arg=None, fallback=""):
    options = QUIPS.get(action)
    if not options:
        return Done(fallback)
    text = random.choice(options)
    return Done(text.replace("{arg}", string.capwords(arg) if isinstance(arg, str) else str(arg)) if arg is not None else text.replace("{arg} ", ""))
