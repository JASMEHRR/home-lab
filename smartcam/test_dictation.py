"""Dictation without a microphone: what is recorded, when it ends, and that silence stays silent."""
import asyncio

import numpy as np
import pytest

import jarvis

TALK = (np.sin(np.arange(1600) / 5) * 4000).astype(np.int16).tobytes()
HUSH = np.zeros(1600, np.int16).tobytes()


@pytest.fixture
def ears(monkeypatch):
    seen = {"hear": [], "audio": None, "dictated": None}

    def transcribe(pcm, dictated=False):
        seen.update(audio=pcm, dictated=dictated)
        return "Dear Sir, hello."
    monkeypatch.setattr(jarvis.brain, "transcribe", transcribe)
    monkeypatch.setattr(jarvis.hands, "hear", seen["hear"].append)
    monkeypatch.setattr(jarvis.hands, "loud", lambda level: True)
    for name in ("start", "stop"):
        monkeypatch.setattr(jarvis.sounds, name, lambda: None)
    yield seen
    jarvis.DICTATION.update(wanted=None, end=False)


def record(chunks):
    async def run():
        jarvis.DICTATION["end"] = False
        blocks = asyncio.Queue()
        for chunk in chunks:
            blocks.put_nowait(chunk)
        asyncio.get_running_loop().call_later(0.2, lambda: jarvis.DICTATION.update(end=True))
        return await asyncio.wait_for(jarvis.dictate(blocks, 300.0, "a"), 5)
    return asyncio.run(run())


def test_words_come_back_as_they_were_said(ears):
    assert record([("a", TALK)] * 5 + [("b", TALK)] * 5) == "Dear Sir, hello."
    assert len(ears["audio"]) == 5 * len(TALK)             # the other microphone is not mixed in
    assert ears["dictated"] is True and ears["hear"] == [True, False]


def test_silence_is_not_turned_into_words(ears):
    assert record([("a", HUSH)] * 20) == ""
    assert ears["audio"] is None and ears["hear"] == [True, False]


def test_loudness_is_measured_against_the_room():
    assert jarvis.loudness(300, 300) == 0.0
    assert 0.4 < jarvis.loudness(2000, 300) < 0.7
    assert jarvis.loudness(30000, 100) == 1.0
    assert jarvis.loudness(0, 0) == 0.0


def test_the_last_word_may_come_after_the_second_tap(ears):
    async def run():
        blocks = asyncio.Queue()
        for _ in range(4):
            blocks.put_nowait(("a", TALK))
        jarvis.DICTATION["end"] = True
        asyncio.get_running_loop().call_later(0.2, blocks.put_nowait, ("a", TALK))
        return await asyncio.wait_for(jarvis.dictate(blocks, 300.0, "a"), 5)
    assert asyncio.run(run())
    assert len(ears["audio"]) == 5 * len(TALK)


def test_a_question_in_the_same_breath_is_noticed():
    assert not jarvis.spoke_on(HUSH * 20 + TALK * 6 + HUSH * 5, 300.0)
    assert jarvis.spoke_on(HUSH * 20 + TALK * 17 + HUSH * 5, 300.0)
    assert not jarvis.spoke_on(b"", 300.0)
