"""The second ear, the first video and the muted microphone, without sound, model or internet."""
import asyncio
import io

import numpy as np
import pytest

import brain
import jarvis
import pc

TALK = (np.sin(np.arange(1600) / 5) * 4000).astype(np.int16).tobytes()
HUSH = np.zeros(1600, np.int16).tobytes()
SURE = {"result": [{"word": "jarvis", "conf": 0.95}]}
UNSURE = {"result": [{"word": "my", "conf": 0.5}], "text": "my"}


def ask(result, said):
    return asyncio.run(jarvis.called(result, said, 300.0))


def test_the_second_ear_only_works_when_the_first_is_not_sure(monkeypatch):
    heard = []
    monkeypatch.setattr(brain, "is_calling", lambda pcm: heard.append(pcm) or True)
    assert ask(SURE, TALK * 10) and heard == []
    assert ask(UNSURE, HUSH * 30 + TALK * 40)
    assert len(heard[0]) == 3 * jarvis.RATE * 2            # three seconds, from where the speech begins
    assert np.abs(np.frombuffer(heard[0], np.int16)[1600 * 3:1600 * 4]).max() > 1000


def test_a_cough_or_silence_is_not_looked_at(monkeypatch):
    monkeypatch.setattr(brain, "is_calling", lambda pcm: pytest.fail("not needed"))
    assert not ask(UNSURE, HUSH * 30)
    assert not ask(UNSURE, HUSH * 10 + TALK * 2 + HUSH * 10)
    assert not ask(UNSURE, b"")


@pytest.mark.parametrize("text, his", [
    ("Jarvis, open WhatsApp.", True), ("Hey, Jarvis.", True), ("Javis turn it off", True), ("Jervis.", True),
    ("The service was good.", False), ("Jordan.", False), ("I told Jarvis to stop.", False), ("", False),
    ("Java is hard.", False), ("Joe visited us.", False),
])
def test_only_his_name_at_the_start_counts(text, his):
    assert bool(brain.HIS_NAME.match(text)) is his


def test_the_question_is_found_behind_a_name_spelled_differently():
    assert brain.after_wake_word("Javis, turn the lights purple.") == "turn the lights purple"


def test_you_two_is_youtube_but_not_when_he_dictates(monkeypatch):
    monkeypatch.setattr(brain, "_parakeet", object())
    monkeypatch.setattr(brain, "_write_down", lambda pcm: "Jarvis, open you two, and play lofi. See you two later.")
    assert brain.transcribe(b"") == "Jarvis, open YouTube, and play lofi. See you two later."
    assert "open you two" in brain.transcribe(b"", dictated=True)


def test_the_first_video_is_played(monkeypatch, opened):
    import spotify
    monkeypatch.setattr(spotify, "started", lambda before, seconds: True)
    page = b'x "videoRenderer":{"videoId":"dQw4w9WgXcQ","a":1} "videoRenderer":{"videoId":"aaaaaaaaaaa"}'
    monkeypatch.setattr(pc.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(page))
    pc.play_on_youtube("the rick roll")
    monkeypatch.setattr(pc.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"nothing here"))
    pc.play_on_youtube("a & b")

    def offline(*a, **k):
        raise OSError("no internet")
    monkeypatch.setattr(pc.urllib.request, "urlopen", offline)
    pc.play_on_youtube("lofi")
    assert opened == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                      "https://www.youtube.com/results?search_query=a%20%26%20b",
                      "https://www.youtube.com/results?search_query=lofi"]


def test_asking_again_is_not_taken_for_his_own_voice(monkeypatch):
    said = "Searching for 'Mr Who's the Boss' on Google, bro."
    monkeypatch.setattr(jarvis, "SPOKEN", [(jarvis.time.time(), said)])
    assert not jarvis.own_voice("Jarvis, search for Mr. Who's the Boss in YouTube")
    assert jarvis.own_voice("searching for mr who's the boss on google bro")


def test_names_are_written_as_people_write_them(monkeypatch):
    monkeypatch.setitem(jarvis.quips.QUIPS, "open", ["Opening {arg}."])
    assert jarvis.quips.line("open", "mcdonald's menu") == "Opening Mcdonald's Menu."
    assert "{arg}" not in jarvis.quips.line("search", "mr who's the boss")


class Lights:
    pass


@pytest.mark.parametrize("arg, plays, said, opened", [
    ("pause", True, "", []), ("pause", False, "Nothing is playing, sir.", []),
    ("play spotify", True, "", []), ("play spotify", False, "I've opened Spotify", ["spotify"]),
])
def test_he_only_says_paused_when_something_was_paused(monkeypatch, arg, plays, said, opened):
    asked, seen = [], []
    monkeypatch.setattr(pc, "media", lambda what: asked.append(what) or plays)
    monkeypatch.setattr(pc, "open_thing", seen.append)
    reply = asyncio.run(jarvis.do_action(Lights(), "media", arg))
    assert reply.startswith(said) and bool(reply) is bool(said)
    assert asked == [arg.split()[0]] and seen == opened


def test_no_jokes_in_his_fixed_lines():
    text = str(jarvis.quips.QUIPS) + str(jarvis.quips.GREETINGS)
    assert not any(word in text.lower() for word in ("bro", "vibe", "slaps", "lowkey", "no cap", "rip"))
