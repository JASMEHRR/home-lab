import http.client
import json
import socket
import threading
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
    "Click the send button", "Please scroll down", "close this window", "Can you type hello world",
    "open notepad and type hello", "Open my Ascend project", "turn on Bluetooth", "turn on dark mode",
    "what is on my screen", "what does this page say", "look at my screen", "show me how to change my wallpaper",
    "Jarvis, please minimize Chrome", "write an email to my professor", "go to settings"])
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
