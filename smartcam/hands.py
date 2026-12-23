"""
Jarvis's hands: the small bar on the screen (localdive) that shows, speaks and works the mouse and keyboard.

  hands.up()            is the bar open?
  hands.ask("...")      hand over what he said, as if he typed it in the bar
  hands.say("...")      show and speak a line there
  hands.hear(True)      show that Jarvis is recording (loud, more and nothing tell how it goes)
  hands.wants(...)      is this a job for the screen, or something Jarvis does himself?

The bar only takes these with its private token, which sits in a file only this Windows user can read.
"""
import json
import os
import re
import socket
import time

BAR = r"D:\Apps\localdive"
INSTANCE = os.path.join(BAR, "data", "local", "Eschatia Labs", "localdive", "run", "instance.json")
_seen = {"status": None, "at": 0.0}


def _send(command, text=""):
    try:
        with open(INSTANCE, encoding="utf-8") as f:
            bar = json.load(f)
        with socket.create_connection(("127.0.0.1", int(bar["port"])), timeout=0.5) as s:
            s.settimeout(3)
            order = {"command": command, "token": bar["token"], "text": text[:900]}
            s.sendall(json.dumps(order).encode() + b"\n")
            reply = json.loads(s.makefile(encoding="utf-8").readline() or "{}")
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return reply if isinstance(reply, dict) and reply.get("ok") else None


def status(max_age=0.0):
    """What the bar is doing: {"speaking", "busy", "asking", "muted"}, or None when it is not open."""
    if time.time() - _seen["at"] > max_age:
        _seen.update(status=_send("status"), at=time.time())
    return _seen["status"]


def up():
    s = status(max_age=1.0)
    return s is not None and not s.get("starting")


def ask(text):
    return _send("ask", text) is not None


def say(line):
    return _send("say", line) is not None


def hear(on):
    return _send("hear", "start" if on else "stop") is not None


def loud(level):
    """How loud he is right now, 0 to 1: the light at the edges of the screen follows his voice."""
    return _send("hear", f"level {level:.2f}") is not None


def more(seconds):
    """The ears stay open for this long, no wake word needed. The light shows it."""
    return _send("hear", f"more {seconds:.0f}") is not None


def cannot_hear():
    """The microphone is muted in Windows: says so once, because his name cannot reach him."""
    return _send("hear", "muted") is not None


def nothing():
    """Recorded, but no words came: the orb goes away again."""
    return _send("hear", "nothing") is not None


SHORT = {"yes", "no", "stop", "okay", "ok", "yeah"}


def short_answer(result):
    """"Jarvis, yes": the one clear word after his name, from the wake-word engine. Else ""."""
    words = result.get("result", [])
    if len(words) < 2 or words[-2].get("word") != "jarvis" or words[-1].get("conf", 0) < 0.9:
        return ""
    return words[-1]["word"] if words[-1].get("word") in SHORT else ""


POLITE = (r"^(?:(?:please|now|then|and|hey|okay|ok|yo|bro|just|jarvis|can you|could you|would you|will you|"
          r"i want you to|i need you to|go ahead and)[ ,]+)*")
# Things you only do on a screen.
VERBS = re.compile(POLITE + r"(?:click|double[- ]click|right[- ]click|tap|type|scroll|press|hit|drag|select|minimi[sz]e|"
                   r"maximi[sz]e|close|quit|switch to|paste|copy|undo|redo|rename|delete|move|save|download|install|"
                   r"uninstall|upload|attach|fill (?:in|out)|launch|open|start|go to|go back|log ?in|sign in|zoom|"
                   r"refresh|reload|hover|send|reply to|show me (?:how|where))\b")
# Everyday verbs: only a screen job together with something that lives on the laptop.
EVERYDAY = re.compile(POLITE + r"(?:turn|switch|set|change|make|create|write|find|search|check|put|add|enable|disable|"
                      r"show|take|book|order|look up|read)\b")
MACHINE = re.compile(r"\b(?:bluetooth|wi-?fi|dark mode|light mode|night light|air ?plane mode|notepad|calculator|"
                     r"microsoft word|in word|excel|powerpoint|chrome|edge|whatsapp|gmail|e-?mails?|spotify|discord|"
                     r"settings|task manager|file explorer|recycle bin|clipboard|screenshot|downloads|folder|desktop)\b")
ON_SCREEN = re.compile(r"\b(?:on|my|the|this|that|current) (?:screen|page|window|tab|button|browser|taskbar|document|"
                       r"website|form|menu|pop-?up)\b")


def wants(text, cmd=None, plain=False, known=lambda name: False):
    """True when this is a job for the bar. cmd: what Jarvis's own instant rules made of it. plain: the bar
    knows it as one of its own simple commands. known(name): can Jarvis open that app or site himself?"""
    q = " ".join(text.lower().split())
    if ON_SCREEN.search(q) and (cmd is None or cmd.action in ("look", "open", "search")):
        return True
    if cmd is not None:
        return cmd.action == "open" and not known(str(cmd.arg))
    return plain or bool(VERBS.search(q) or (EVERYDAY.search(q) and MACHINE.search(q)))
