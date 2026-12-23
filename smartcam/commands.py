"""
Fast command router: understands home commands straight from the words, with no model call,
so they run instantly and Jarvis only ever reports what actually happened.

parse(text) -> Command or None. Anything that is not a command goes to the local model instead.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from effects import COLOURS, MODES, WHITES

import pc

IST = timezone(timedelta(hours=5, minutes=30))
WORD_NUMBERS = {"ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
                "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "full": 100, "max": 100,
                "maximum": 100, "half": 50, "minimum": 5, "lowest": 5}


@dataclass
class Command:
    action: str                 # off, on, colour, mode, brightness, brighter, dimmer, music_on, music_off, time
    arg: object = None
    reply: str = ""             # what Jarvis says once it has worked
    extra: dict = field(default_factory=dict)


def _has(t, *words):
    return any(re.search(rf"\b{w}\b", t) for w in words)


NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "fifteen": 15, "twenty five": 25, "forty five": 45, "half an": 0.5, **WORD_NUMBERS}
A_TIME = r"(\d+(?:\.\d+)?|" + "|".join(sorted((n for n in NUMBER), key=len, reverse=True)) + r")[ -]?(second|sec|minute|min|hour)s?"


def _seconds(number, unit):
    value = float(number) if number[0].isdigit() else NUMBER[number]
    return round(value * {"s": 1, "m": 60, "h": 3600}[unit[0]])


def _laptop(raw):
    """What desk.py does at once: windows, tabs, clicks by name, exact volume, timers."""
    q = re.sub(r"^(?:please |can you |could you |would you |just |now |go and )+|(?: please| for me| now| again)+$", "",
               " ".join(raw.lower().split()))
    this = r"(?:the |this |that |my |current )*"

    m = re.match(rf"^(?:set |start |put on )?(?:a |an |the )?(?:timer|alarm) (?:for |of |to )?{A_TIME}$", q) or \
        re.match(rf"^(?:set |start )?(?:a |an )?{A_TIME} timer$", q)
    if m:
        return Command("timer", (_seconds(m.group(1), m.group(2)), ""), reply=f"Timer set for {m.group(1)} {m.group(2)}s.")
    m = re.match(rf"^remind me in {A_TIME} (?:to |about |that )?(.+)$", q)
    if m:
        return Command("timer", (_seconds(m.group(1), m.group(2)), m.group(3)), reply="I'll remind you.")
    m = re.match(rf"^remind me (?:to |about |that )?(.+) in {A_TIME}$", q)
    if m:
        return Command("timer", (_seconds(m.group(2), m.group(3)), m.group(1)), reply="I'll remind you.")
    if re.match(r"^(?:cancel|stop|delete|clear) (?:the |my |all )*(?:timers?|alarms?|reminders?)$", q):
        return Command("timer", None, reply="Timer cancelled.")

    m = re.match(r"^(?:set |put |turn |change )?(?:the )?(?:volume|sound)(?: up| down)?(?: to| at)? (\d{1,3}|"
                 + "|".join(WORD_NUMBERS) + r")(?: ?%| percent)?$", q)
    if m:
        level = int(m.group(1)) if m.group(1).isdigit() else WORD_NUMBERS[m.group(1)]
        return Command("sound", min(100, level), reply=f"Volume {min(100, level)}.")
    if re.match(r"^(?:mute|silence)(?: (?:it|this|that|the (?:sound|laptop|volume|music|video)|everything))?$", q):
        return Command("sound", "mute", reply="Muted.")
    if re.match(r"^unmute(?: (?:it|this|that|the (?:sound|laptop|volume|music|video)|everything))?$", q):
        return Command("sound", "unmute", reply="Sound on.")
    if re.match(r"^turn (?:it|this|that|the (?:music|song|video|sound)) (up|down)$", q):
        return Command("volume", q.rsplit(" ", 1)[1], reply="Louder." if q.endswith("up") else "Quieter.")

    if re.match(r"^play (?:me )?(?:some |a |any )?(?:music|songs?|something|anything)$", q):
        return Command("media", "play spotify", reply="Playing.")
    if re.match(rf"^(?:close|exit) {this}tab$", q):
        return Command("tab", "close", reply="Closed.")
    m = re.match(rf"^(?:(?:go to|switch to|show|open|reopen|restore|bring back) )?{this}(next|previous|last|new|closed|last closed)(?: closed)? tab$", q)
    if m or re.match(r"^switch tabs?$", q):
        word = m.group(1) if m else "next"
        what = "reopen" if "closed" in q or q.startswith(("reopen", "restore", "bring back")) else \
            {"next": "next", "new": "new"}.get(word, "previous")
        return Command("tab", what, reply="Done.")
    if re.match(r"^open (?:a |another )?(?:new )?tab$", q):
        return Command("tab", "new", reply="New tab.")

    if re.match(r"^(?:show (?:me )?(?:the |my )?desktop|(?:minimi[sz]e|hide) (?:everything|all(?: the)?(?: windows)?))$", q):
        return Command("window", "desktop", reply="Done.")
    m = re.match(rf"^(minimi[sz]e|maximi[sz]e|hide|close|enlarge) {this}(?:window|it|this|that|one|screen)$", q) or \
        re.match(r"^(minimi[sz]e|maximi[sz]e)$", q)
    if m:
        what = {"min": "minimize", "hid": "minimize", "clo": "close"}.get(m.group(1)[:3], "maximize")
        return Command("window", what, reply="Closed." if what == "close" else "Done.")
    if re.match(r"^(?:switch|change|go to the (?:other|next|last|previous)) windows?$", q):
        return Command("window", "switch", reply="Done.")
    m = re.match(r"^(?:switch|go|change|take me|bring me)(?: over| back)* to (?:the |my )?(.+?)(?: window| tab| app)?$", q)
    if m and q.startswith("go to") and m.group(1) not in {**pc.SITES, **pc.PROGRAMS}:
        m = None                                         # "go to settings" can be a page of the program in front
    if m and not re.search(r"\b(?:sleep|bed|room|top|bottom|end|mode|page|music|lights?|start|website|site)\b|\.", m.group(1)):
        return Command("switch", m.group(1), reply="Done.")

    # "Restore pages" is the question Chrome asks after it was closed hard; he heard "rest over pages" too
    if re.match(r"^(?:(?:on|in) \w+ )?(?:click |press |hit |tap )?(?:on )?(?:the )?rest(?:ore|ored|ores|oring| ?over| ?or) ?(?:the |my )?pages?(?: button)?$", q):
        return Command("click", ("restore pages", next((b for b in pc.BROWSERS if f" {b} " in f" {q} "), "")), reply="Clicked.")
    names = "|".join(pc.BROWSERS)
    m = re.match(rf"^(?:(?:on|in) ({names}),? )?(?:click|tap|press|hit)(?: on)? (?:the )?(.+?)(?: (?:on|in) ({names}))?$", q)
    if m and not re.match(r"^(?:enter|return|escape|esc|space|tab|delete|backspace|control|ctrl|alt|shift|windows|f\d+|page (?:up|down)"
                          r"|play|pause|next|(?:first|second|third|last)\b.*|\w)$|.*\b(?:key|times|and|then)\b|.*\+", m.group(2)):
        return Command("click", (m.group(2), m.group(1) or m.group(3) or ""), reply="Clicked.")

    if re.match(r"^(?:what(?: is|'s|s)? (?:this |that |the )?(?:song|track|music)(?: is this| is playing| name| playing)?(?: is this)?|what(?: is|'s|s) playing)$", q):
        return Command("song", reply="")
    if re.match(r"^(?:what(?: is|'s|s)? (?:the |today'?s )?(?:date|day)(?: is it)?(?: today)?|what day is it(?: today)?|today'?s date)$", q):
        return Command("time", reply=datetime.now(IST).strftime("%A, %d %B.").replace(" 0", " "))
    if re.match(r"^(?:(?:what(?: is|'s|s)|how(?: is|'s|s)|show|check)? ?(?:the |my )?battery(?: level| percentage| status| life)?(?: left)?"
                r"|how much (?:battery|charge)(?: is| do i have)?(?: left)?)$", q):
        return Command("battery", reply="")
    if re.match(r"^(?:what(?: is|'s|s)|how(?: is|'s|s)|show me|check)? ?(?:the |today'?s )?weather(?: today| like| outside| like today)*$", q):
        return Command("search", "weather today", reply="Here's the weather.")
    if re.match(r"^(?:take|grab|capture) (?:a |the )?(?:screen ?shot|screen)(?: of .+)?$|^screen ?shot$", q):
        return Command("laptop", "screenshot", reply="Saved in your Screenshots folder.")
    if re.match(r"^lock (?:the |my |this )?(?:laptop|computer|pc|screen|it)$", q):
        return Command("laptop", "lock", reply="Locked.")
    if re.match(r"^(?:shut ?down|restart|reboot|turn off|switch off)(?: the| my| this)? (?:laptop|computer|pc|system)$|^(?:shut ?down|reboot)$", q):
        return Command("refuse", reply="I won't do that by voice, sir. It is too easy to mishear.")
    m = re.match(r"^(?:turn|switch) (?:on|off) (?:the )?(bluetooth|wi ?-?fi|dark mode|night light|airplane mode)$", q)
    if m:
        page = m.group(1).replace("-", " ")
        return Command("open", f"{page} settings", reply="You can switch it here, sir.", extra={"say": True})
    if re.match(r"^(?:thank you|thanks|thank you so much|thanks a lot|shut up|be quiet|quiet|hush|never ?mind|forget it|nothing|cancel|okay|ok|cool|nice)$", q):
        return Command("nothing", reply="Of course, sir.")

    m = re.match(r"^(?:close|quit|exit|shut)(?: down)? (?:the |my )?(.{3,}?)(?: app| browser| window| tab)?$", q)
    if m and len(m.group(1).split()) <= 3 and not re.search(
            r"\b(?:lights?|lamp|strip|door|curtains?|everything|all|this|that|laptop|computer|pc|menu|popup|pop up|ad|dialog|and)\b", m.group(1)):
        return Command("close", m.group(1), reply="Closed.")
    return None


def parse(text):
    text = re.sub(r"(?i)\b(?:uh+|um+|uhm|er+m?|hmm+)\b[,.]?\s*", "", text)
    if len(text.split()) > 16:          # long talk is not a quick command; the model decides (and is checked)
        return None
    t = " " + re.sub(r"[^a-z0-9% ]", " ", text.lower()) + " "
    t = re.sub(r"\s+", " ", t).replace(" c c t v ", " cctv ")
    lightish = _has(t, "light", "lights", "lamp", "strip", "led", "leds", "room") or _has(t, "mode")

    # teaching faces and objects (names come from the original words)
    raw = re.sub(r"^\W*(okay |ok |hey )?(jarvis\W+)?", "", text.strip(), flags=re.I).rstrip(" .!?")
    raw = re.sub(r"(?i)[\s,]+jarvis$", "", raw)
    # music comes before the lights: "play Blinding Lights on Spotify" does not switch anything on
    # "open YouTube and play the Rick Roll" is one thing, not a job for the mouse
    m = re.match(r"(?i)^(?:please\s+)?(?:open|launch|start|go to) (?:up )?(youtube|google)\b(?: (?:in|on) (?:chrome|edge|brave))?[\s,.]*(?:and |then )*"
                 r"(?:play|put on|watch|search(?: up)?(?: for)?|look up|look for|find)(?: me)? (.+)$",
                 raw)
    if m and m.group(2).lower() not in ("something", "a video", "a song", "music", "some music"):
        if m.group(1).lower() == "google":
            return Command("search", m.group(2), reply=f"Searching for {m.group(2)}.")
        if not re.search(r"(?i)\b(?:play|put on|watch)(?: me)? " + re.escape(m.group(2)), raw):
            return Command("youtube_search", m.group(2), reply="Searching YouTube.")
        return Command("youtube", m.group(2), reply=f"Playing {m.group(2)} on YouTube.")

    m = (re.match(r"(?i)^(?:please\s+)?(?:open|launch|start|go to) (?:up )?spotify\b(?: (?:in|on) \w+)?[\s,.]*(?:and |then )*(?:play ?|put on )(?:me )?(?:the song )?(.+)$", raw)
         or re.match(r"(?i)^(?:please\s+)?(?:play|put on)(?: me)?(?: the song)? (.+?),? (?:on|in|from) spotify$", raw))
    if m and m.group(1).lower() not in ("something", "a song", "music", "some music", "it", "songs"):
        return Command("spotify", m.group(1), reply="Playing it on Spotify.")
    # he hears "Rickroll" as "recroll", "wreck roll" or "Rick rule"
    if re.match(r"(?i)^(?:(?:please|play|do|start|open youtube(?: and)?|me|the|a) )*(?:rick|rec|wreck|rig|rik)[ -]?(?:roll|rule|role|crawl|rol)(?:ed|ing)?(?: (?:song|video|on youtube))*$", raw):
        return Command("youtube", "rick roll", reply="Playing it on YouTube.")
    quick = _laptop(raw)
    if quick:
        return quick
    m = re.match(r"(?i)^(?:please\s+)?play (.+?) on youtube$", raw) or re.match(r"(?i)^youtube (.+)$", raw)
    if m:
        return Command("youtube", m.group(1), reply=f"Playing {m.group(1)} on YouTube.")

    if re.search(r"(?i)\b(learn|remember|save|scan|add)\b.*\bmy face\b", raw):
        return Command("learn_face", "me", reply="")
    m = (re.search(r"(?i)\b(?:learn|remember|save|scan|add)\b.*\bface\b\W*(?:(?:his|her|their)\s+)?(?:name is|it'?s|as|of|called|for)\s+([A-Za-z][A-Za-z \-]{0,30})$", raw)
         or re.search(r"(?i)^(?:meet|say hi to|this is my (?:friend|brother|sister|mom|mum|dad|roommate|cousin))\s+([A-Za-z][A-Za-z \-]{0,30})$", raw))
    if m:
        return Command("learn_face", m.group(1).strip(), reply="")
    m = re.search(r"(?i)\bforget\s+(?:the face of\s+)?([A-Za-z][A-Za-z \-]{0,30}?)(?:'s face| face)$", raw)
    if m:
        return Command("forget_face", m.group(1).strip(), reply="")
    if _has(t, "who do you know", "whose faces do you know", "which faces do you know", "who can you recognise",
            "who can you recognize"):
        return Command("list_faces", reply="")
    m = (re.search(r"(?i)\b(?:remember|learn|save)\s+this(?:\s+(?:object|thing|item))?\W*(?:as|it'?s|its|this is|called)\s+(?:my\s+|a\s+|the\s+)?([A-Za-z][A-Za-z \-]{0,30})$", raw)
         or re.search(r"(?i)^this is my\s+([A-Za-z][A-Za-z \-]{0,30}?)\W+remember it$", raw))
    if m:
        return Command("learn_object", m.group(1).strip(), reply="")
    m = re.search(r"(?i)\bforget\s+(?:the\s+|my\s+)?([A-Za-z][A-Za-z \-]{0,30}?)\s+object$", raw)
    if m:
        return Command("forget_object", m.group(1).strip(), reply="")
    if _has(t, "what objects do you know", "what things do you know", "what do you remember"):
        return Command("list_objects", reply="")

    # CCTV: "I'm going out, watch the room", "guard the room", "CCTV mode", "stop watching"
    if _has(t, "stop watching", "stop guarding", "cctv off", "stop cctv", "stand down"):
        return Command("guard_off", reply="Done watching the room, sir.")
    if _has(t, "watch the room", "guard the room", "cctv mode", "cctv", "keep an eye on the room", "keep watch",
            "watch my room", "watch that room", "watch this room", "security mode", "guard mode"):
        return Command("guard_on", reply="Understood, sir. You have ten seconds to leave, then I'll watch the room until you're back.")

    # coming back / leaving the room (checked first: "I'm back, it's still on music mode" is a greeting)
    if re.match(r"^ (i m|i am|im) (back|home) ", t):
        return Command("welcome", reply="")
    if _has(t, "going to (a |another |the |a different )?(room|bed|sleep)", "heading out", "going out", "i m leaving",
            "i am leaving", "leaving now", "good night", "goodnight", "i m off", "see you later", "bye jarvis", "goodbye"):
        return Command("off", reply="Lights off. See you soon, sir.")

    # music mode (not when just talking about it: "why is it still on music mode")
    talking_about = _has(t, "still", "why", "connected", "stuck", "is it", "was")
    if not talking_about and re.match(r"^ ((please|can you|turn on|start|switch to|go to|put on|enable) )*(music mode|music sync|sync to (the )?music|dance to)", t) \
            or re.match(r"^ (stop|end|turn off|disable) music mode", t):
        if _has(t, "stop", "off", "end", "disable"):
            return Command("music_off", reply="Music mode off.")
        return Command("music_on", reply="Music mode on. Play something.")

    # default colour ("make purple the default colour", "default lights purple at 100")
    if _has(t, "default", "usual", "always"):
        for name in sorted(list(WHITES) + list(COLOURS), key=len, reverse=True):
            if _has(t, name):
                m = re.search(r"\b(\d{1,3})\b", t)
                level = max(5, min(100, int(m.group(1)))) if m else 100
                return Command("default", (name, level), reply=f"{name.capitalize()} at {level} percent is now the default, sir.")

    # off / on
    if re.search(r"\b(turn|switch|shut|put) (the |our |my |all )?(lights?|lamp|strip|leds?) (off|of)\b", t) or \
       re.search(r"\b(turn|switch|shut) (off|of) (the |our |my |all )?(the )?(lights?|lamp|strip|leds?)\b", t) or \
       _has(t, "lights off", "lights out", "kill the lights", "go dark", "lights down completely"):
        return Command("off", reply="Lights off.")
    if re.search(r"\b(turn|switch|put) (the )?(lights?|lamp|strip|leds?) on\b", t) or \
       re.search(r"\b(turn|switch) on (the )?(lights?|lamp|strip|leds?)\b", t) or _has(t, "lights on"):
        return Command("on", reply="Lights on.")

    # modes ("ocean mode", "set the lights to aurora", "night light")
    for name in MODES:
        if _has(t, f"{name} mode", f"{name} lights", f"{name} light") or (lightish and _has(t, name)):
            return Command("mode", name, reply=f"{name.capitalize()} mode.")
    if _has(t, "night light"):
        return Command("mode", "night", reply="Night light.")

    # brightness
    m = re.search(r"\b(\d{1,3})\s*(%|percent)", t) or \
        (lightish and re.search(r"\b(?:brightness|bright|to|at)\s+(\d{1,3})\b", t))
    a_sum = re.search(r"\b(?:percent|per cent)\s+of\b|%\s*of\b|\b(?:what|how much|calculate|marks|battery|volume)\b", t)
    if m and (lightish or _has(t, "brightness") or (("%" in m.group(0) or _has(t, "percent")) and not a_sum)):
        level = max(5, min(100, int(m.group(1))))
        return Command("brightness", level, reply=f"Brightness {level} percent.")
    for word, level in WORD_NUMBERS.items():
        if _has(t, "brightness") and _has(t, word):
            return Command("brightness", level, reply=f"Brightness {level} percent.")
    if _has(t, "brighter", "more light", "brighten", "lights up"):
        return Command("brighter", 25, reply="Brighter.")
    if _has(t, "dimmer", "dim the", "darker", "less light", "dim it", "lower the lights", "dim"):
        return Command("dimmer", 25, reply="Dimmed.")

    # colours ("make it blue", "lights purple", "change colour to teal")
    for name in sorted(list(WHITES) + list(COLOURS), key=len, reverse=True):
        if _has(t, name) and (lightish or _has(t, "colour", "color", "make it", "change it", "set it", "go", "turn")):
            return Command("colour", name, reply=f"{name.capitalize()}.")

    # looking through the cameras
    if _has(t, "who is here", "who s here", "who is in the room", "who s in the room", "anyone here", "anybody here",
            "is anyone", "who is there", "who do you see", "how many people"):
        return Command("look", "room", reply="")
    if _has(t, "what am i holding", "what s in my hand", "what is in my hand", "what is this", "what s this",
            "look at this", "how do i look", "what am i wearing", "read this", "what colour is this",
            "what color is this", "can you see me", "do you see me"):
        return Command("look", "close", reply="")
    if _has(t, "what do you see", "what can you see", "look around", "describe the room", "what s going on",
            "use your eyes", "take a look"):
        return Command("look", "both", reply="")

    # the way people really say it (the model is slow and often wrong with these)
    if _has(t, "too dark in here", "too dark here", "it s too dark", "so dark in here"):
        return Command("brighter", 25, reply="Brighter.")
    if _has(t, "too bright in here", "too bright here", "it s too bright", "so bright in here"):
        return Command("dimmer", 25, reply="Dimmer.")
    if re.search(r"\bcan(?: ?not| ?t) hear (?:it|that|the (?:music|song|video|movie))\b", t):
        return Command("volume", "up", reply="Louder.")
    if re.search(r"\b(?:this|that) (?:song|track) (?:is (?:so |really )?(?:trash|bad|mid|boring|terrible|awful|garbage)|sucks)\b", t):
        return Command("media", "next", reply="Next one.")
    m = re.match(r"(?i)^(?:please\s+)?put on some (.+)$", raw)
    if m:
        return Command("youtube", m.group(1), reply=f"Playing {m.group(1)} on YouTube.")

    # laptop media and volume
    media_word = r"(music|song|songs|track|video|it|this|playback|spotify|youtube)"
    if re.search(rf"\b(pause|stop) (the )?{media_word}\b", t) or re.fullmatch(r" (pause|stop) ", t):
        return Command("media", "pause", reply="Paused.")
    if re.search(rf"\b(play|resume|unpause|continue) (the )?{media_word}\b", t) or re.fullmatch(r" (play|resume) ", t):
        return Command("media", "play spotify" if _has(t, "spotify") else "play", reply="Playing.")
    if re.search(rf"\b(next|skip)( {media_word}| this)?\b", t) and not _has(t, "next week", "next time"):
        return Command("media", "next", reply="Next one.")
    if re.search(rf"\b(previous|last|go back)( {media_word})\b", t):
        return Command("media", "previous", reply="Going back.")
    if _has(t, "unmute", "mute", "mute it"):
        return Command("volume", "mute", reply="Muted." if not _has(t, "unmute") else "Unmuted.")
    if _has(t, "volume up", "louder", "turn up the volume", "turn the volume up", "increase the volume", "raise the volume"):
        return Command("volume", "up", reply="Louder.")
    if _has(t, "volume down", "quieter", "lower the volume", "turn down the volume", "turn the volume down",
            "decrease the volume", "reduce the volume"):
        return Command("volume", "down", reply="Quieter.")

    # opening, searching, YouTube (uses the original words for the query)
    raw = re.sub(r"^\W*(jarvis\W+)?", "", text.strip(), flags=re.I).rstrip(" .!?")
    m = re.match(r"(?i)^(?:please\s+)?play (?:me )?(?:some (?!music|songs?|thing))?(?!some\b|something\b|anything\b|music\b|(?:a|the|my) (?:song|music|video)s?$)(.+)$", raw)
    if m and not _has(t, "mode", "game", "chess", "spotify"):
        return Command("youtube", m.group(1), reply=f"Playing {m.group(1)} on YouTube.")
    m = (re.match(r"(?i)^(?:please\s+)?(?:search|look up|look for|find)(?: for)? (.+?),? (?:on|in) youtube$", raw)
         or re.match(r"(?i)^(?:please\s+)?(?:on|in) youtube,? (?:search|look|find)(?: up)?(?: for)? (.+)$", raw)
         or re.match(r"(?i)^(?:please\s+)?search youtube for (.+)$", raw))
    if m:
        return Command("youtube_search", m.group(1), reply="Searching YouTube.")
    m = re.match(r"(?i)^(?:please\s+)?(?:search|google|look up)(?: for)? (.+)$", raw)
    if m:
        return Command("search", m.group(1), reply=f"Searching for {m.group(1)}.")
    m = re.match(r"(?i)^(?:please\s+)?(?:open|launch|start) (?:the |my )?(.+?)(?: app)?$", raw)
    if m and "mode" not in m.group(1).lower():
        return Command("open", m.group(1).lower().strip(), reply=f"Opening {m.group(1)}.")

    # time
    if _has(t, "what time", "the time", "time is it"):
        now = datetime.now(IST)
        return Command("time", reply=f"It's {now.strftime('%I:%M %p').lstrip('0')}, sir.")
    return None
