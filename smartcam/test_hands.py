import asyncio
import http.client
import json
import socket
import threading
import types
from http.server import ThreadingHTTPServer

import pytest

import commands
import face
import hands
import pc

KNOWN = {**pc.APPS, **pc.SITES}


def wants(text, plain=False):
    return hands.wants(text, commands.parse(text), plain, lambda name: name.lower().strip() in KNOWN)


@pytest.mark.parametrize("text", [
    "Please scroll down", "Can you type hello world",
    "open notepad and type hello", "Open my Ascend project", "turn on Bluetooth", "turn on dark mode",
    "what is on my screen", "what does this page say", "look at my screen", "show me how to change my wallpaper",
    "Jarvis, please minimize Chrome and open Word", "write an email to my professor", "go to settings"])
def test_screen_jobs_go_to_the_bar(text):
    assert wants(text)


@pytest.mark.parametrize("text", [
    "turn off the lights", "turn on the lights", "make it purple", "party mode", "play some music", "next song",
    "volume up", "what am I holding", "who is in the room", "watch the room", "what time is it", "open youtube",
    "open spotify", "tell me a joke", "who won the world cup in 2022", "how are you", "write me a poem about rain",
    "I'm back", "what should I eat tonight", "set the brightness to 40 percent"])
def test_home_and_chat_stay_with_jarvis(text):
    assert not wants(text)


def test_the_bars_own_simple_commands_go_to_the_bar():
    assert wants("dark theme", plain=True)
    assert not wants("turn off the lights", plain=True)


@pytest.fixture
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), face.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()
    face.ASK["run"] = None
    face.EARS["on"] = True
    face.LISTEN.clear()


def call(port, method, path, body=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, json.dumps(body or {}) if method == "POST" else None, {k.capitalize(): v for k, v in headers.items()})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def test_ask_gives_the_answer_to_the_bar(server):
    assert call(server, "POST", "/ask", {"text": "hi"})[0] == 503          # still loading
    face.ASK["run"] = lambda text, plain: {"say": f"{text} {plain}"}
    status, data = call(server, "POST", "/ask", {"text": "lights", "plain": True})
    assert (status, json.loads(data)) == (200, {"say": "lights True"})

    def broken(text, plain):
        raise RuntimeError("x")
    face.ASK["run"] = broken
    assert call(server, "POST", "/ask", {"text": "lights"})[0] == 503


def test_ears_and_mic_button(server):
    assert call(server, "POST", "/ears", {"on": False})[0] == 204
    assert face.EARS["on"] is False
    assert call(server, "POST", "/listen")[0] == 204
    assert face.LISTEN.is_set()


@pytest.mark.parametrize("path", ["/dictate", "/ask", "/cmd", "/listen", "/ears", "/signal"])
def test_other_websites_cannot_send_orders(server, path):
    before = len(face.COMMANDS)
    assert call(server, "POST", path, {"text": "lights off"}, origin="https://example.com")[0] == 403
    assert call(server, "POST", path, {"text": "lights off"}, host="example.com")[0] == 403
    assert len(face.COMMANDS) == before


def test_other_websites_cannot_read_the_phone_link(server):
    assert call(server, "GET", "/phone-link", host="example.com")[0] == 403
    assert call(server, "GET", "/phone-link", origin="https://example.com")[0] == 403


def test_his_own_page_still_works(server):
    assert call(server, "POST", "/ping", origin=f"http://127.0.0.1:{server}")[0] == 204
    assert call(server, "GET", "/status")[0] == 200


def test_the_bar_gets_the_token_and_the_words(tmp_path, monkeypatch):
    got = []
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        for reply in (b'{"ok": true}\n', b'{"ok": false}\n'):
            c, _ = listener.accept()
            with c, c.makefile("rwb") as f:
                got.append(json.loads(f.readline()))
                f.write(reply)
    threading.Thread(target=serve, daemon=True).start()
    path = tmp_path / "instance.json"
    monkeypatch.setattr(hands, "INSTANCE", str(path))
    assert not hands.ask("open calculator")                                # no bar
    path.write_text(json.dumps({"port": listener.getsockname()[1], "token": "t"}))
    assert hands.ask("open calculator")
    assert not hands.say("hello")                                          # the bar refused
    assert got[0] == {"command": "ask", "token": "t", "text": "open calculator"}
    listener.close()


def heard(*words, sure=0.95):
    return {"result": [{"word": w, "conf": sure} for w in words]}


def test_one_word_answers_need_his_name_and_must_be_clear():
    assert hands.short_answer(heard("jarvis", "yes")) == "yes"
    assert hands.short_answer(heard("hey", "jarvis", "stop")) == "stop"
    assert hands.short_answer(heard("yes")) == ""
    assert hands.short_answer(heard("jarvis", "yes", sure=0.7)) == ""
    assert hands.short_answer(heard("jarvis", "what")) == ""
    assert hands.short_answer(heard("jarvis", "stop", "music")) == ""


def test_dictation_is_asked_for_and_ended_over_the_local_link(server):
    ended = []
    assert call(server, "POST", "/dictate", {"on": True})[0] == 503
    face.DICTATE.update(run=lambda: {"text": "hello there"}, end=lambda: ended.append(1))
    try:
        status, data = call(server, "POST", "/dictate", {"on": True})
        assert (status, json.loads(data)) == (200, {"text": "hello there"})
        assert call(server, "POST", "/dictate", {"on": False})[0] == 204 and ended == [1]

        def broken():
            raise RuntimeError("secret words")
        face.DICTATE["run"] = broken
        status, data = call(server, "POST", "/dictate", {"on": True})
        reply = json.loads(data)
        assert status == 200 and "text" not in reply and "secret" not in reply["error"]
    finally:
        face.DICTATE.update(run=None, end=None)


def test_the_orb_is_told_how_the_listening_goes(monkeypatch):
    sent = []
    monkeypatch.setattr(hands, "_send", lambda command, text="": sent.append((command, text)) or {"ok": True})
    assert hands.hear(True) and hands.loud(0.456) and hands.hear(False) and hands.more(5.0) and hands.nothing()
    assert sent == [("hear", "start"), ("hear", "level 0.46"), ("hear", "stop"), ("hear", "more 5"), ("hear", "nothing")]


@pytest.mark.parametrize("line, quiet", [("done", True), ("failed", None)])
def test_what_was_carried_out_is_shown_but_not_said(monkeypatch, line, quiet):
    import jarvis

    async def command(fx, cmd):
        return jarvis.quips.line("open", "youtube") if line == "done" else "It isn't open, sir."
    monkeypatch.setattr(jarvis, "run_command", command)
    reply = asyncio.run(jarvis.reply_to_bar(types.SimpleNamespace(strip=None), "open youtube", False))
    assert reply.get("quiet") is quiet and reply["say"]


def test_only_the_program_that_was_named_is_closed(monkeypatch):
    windows = [(1, "claude.exe", "Claude"), (2, "msedge.exe", "News"), (3, "chrome.exe", "Mail"), (4, "msedge.exe", "Music"),
               (5, "applicationframehost.exe", "Calculator"), (6, "explorer.exe", "Program Manager")]
    closed = []
    monkeypatch.setattr(pc, "_windows", lambda: windows)
    monkeypatch.setattr(pc.ctypes.windll.user32, "PostMessageW", lambda handle, *rest: closed.append(handle.value))
    assert [pc.close_thing(n) for n in ("browser", "Microsoft Edge", "calculator", "file explorer", "claude")] == [1, 2, 1, 0, 0]
    assert closed == [2, 2, 4, 5]


class Button:
    def __init__(self, name, kind=50000):
        self.CachedName, self.CachedControlType = name, kind


@pytest.mark.parametrize("asked, title, names, wanted", [
    ("restore pages", "Restore pages?", ["Close", "Restore"], "Restore"),
    ("rest over pages", "Restore pages?", ["Close", "Restore"], "Restore"),
    ("the sine in button", "Mail", ["Sign up", "Sign in"], "Sign in"),
    ("send", "Mail", ["Send"], None),                     # can't be taken back: the screen part asks first
    ("the blue one", "Mail", ["Sign in"], None),
    ("keep it", "Mail", ["Keep item and delete the rest"], None),
])
def test_clicks_by_name_and_leaves_the_risky_ones(monkeypatch, asked, title, names, wanted):
    import desk
    used = []
    monkeypatch.setattr(desk, "front", lambda: (1, "app.exe", title))
    monkeypatch.setattr(pc, "_windows", lambda: [(1, "app.exe", title)])
    monkeypatch.setattr(desk, "_uia", lambda: (ZeroDivisionError, None, None))
    monkeypatch.setattr(desk, "_things", lambda uia, handle, kinds: [(n, 50000, True, Button(n)) for n in names])
    monkeypatch.setattr(desk, "_use", lambda lib, e, error: used.append(e.CachedName) or True)
    assert desk.click(asked, seconds=0) == wanted and used == ([wanted] if wanted else [])


def test_a_timer_speaks_later_even_when_the_bar_asked(monkeypatch):
    import jarvis
    said = []

    async def speak(fx, line, **k):
        said.append((line, jarvis.REPLY.get()))
    monkeypatch.setattr(jarvis, "speak", speak)

    async def ask():
        jarvis.REPLY.set([])
        first = jarvis.set_timer(None, (0.05, "drink water"), "I'll remind you.")
        jarvis.set_timer(None, (30, ""), "Timer set.")
        await asyncio.sleep(0.12)
        return first, jarvis.set_timer(None, None, "Timer cancelled."), jarvis.set_timer(None, None, "Timer cancelled.")
    assert asyncio.run(ask()) == ("I'll remind you.", "Timer cancelled.", "No timer is running, sir.")
    assert said == [("You wanted a reminder, sir. Drink water.", None)]


@pytest.mark.parametrize("name, wanted", [("Spotify in Chrome", "https://open.spotify.com"), ("netflix", "https://www.netflix.com"),
                                          ("wifi settings", "ms-settings:network-wifi"), ("downloads folder", "shell:Downloads"),
                                          ("chrome", "shell:AppsFolder\\Chrome"), ("discord", "https://discord.com/app")])
def test_open_just_opens(monkeypatch, opened, name, wanted):
    import desk
    monkeypatch.setattr(desk, "load_apps", lambda: {"google chrome": "Chrome", "chrome remote desktop": "x", "word": "Word"})
    assert desk.knows(name.lower()) and desk.open_it(name) == "" and opened == [wanted]


def test_russian_letters_are_heard_again_in_english(monkeypatch):
    import brain
    monkeypatch.setattr(brain, "load_ears", lambda: None)
    monkeypatch.setattr(brain, "_parakeet", object())
    monkeypatch.setattr(brain, "_whisper_english", lambda pcm, dictated: "Click restore, Jarvis.")
    monkeypatch.setattr(brain, "_write_down", lambda pcm: "\u041a\u043b\u0438\u043a\u0435\u0440")
    assert brain.transcribe(b"") == "Click restore, Jarvis."
    monkeypatch.setattr(brain, "_write_down", lambda pcm: "Open the caf\u00e9.")
    assert brain.transcribe(b"") == "Open the caf\u00e9."


@pytest.mark.parametrize("heard, answered", [
    ("Garless, so it's quite a fair.", False), ("Janus something.", False), ("fish", False),
    ("What is the capital of France", True), ("tell me a joke", True), ("so why is the sky blue", True),
    ("18 percent of 2500", True), ("capital of France", True), ("Is that a fish?", True)])
def test_nothing_is_made_up_about_misheard_words(monkeypatch, heard, answered):
    import jarvis
    asked = []

    monkeypatch.setattr(jarvis.bridge, "connected", lambda: asked.append(heard) or 1 / 0)
    try:
        said = asyncio.run(jarvis.reply_to_bar(types.SimpleNamespace(strip=None), heard, False))["say"]
    except ZeroDivisionError:
        said = "the model was asked"
    assert bool(asked) == answered and (answered or said == "I didn't catch that, sir.")


@pytest.mark.parametrize("name, closed", [("music", ["Close tab 2"]), ("up", []), ("the rapist", []), ("setup guide", ["Close tab 1"])])
def test_only_the_tab_that_was_named_is_closed(monkeypatch, name, closed):
    import desk
    tabs = [("Setup guide", "Close tab 1"), ("My Music - Spotify", "Close tab 2")]
    done = []
    monkeypatch.setattr(desk, "_uia", lambda: (ZeroDivisionError, None, None))
    monkeypatch.setattr(pc, "_windows", lambda: [(1, "chrome.exe", "Setup guide - Google Chrome")])
    monkeypatch.setattr(desk, "_things", lambda uia, h, kinds: [(t, 50019, True, b) for t, b in tabs])
    monkeypatch.setattr(desk, "_in", lambda uia, tab: [(tab, 50000, True, tab)])
    monkeypatch.setattr(desk, "_use", lambda lib, button, error: done.append(button) or True)
    assert desk.close(name) == ("" if closed else "It isn't open, sir.") and done == closed
