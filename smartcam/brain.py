"""
Jarvis's brain, all on this laptop: faster-whisper turns speech into text, and the local Qwen 3.5 model
(through Ollama) writes the answer. No audio or question leaves the laptop; only the answer text goes to
Voice Monkey so the Echo can speak it.

Needs Ollama running with qwen3.5:4b pulled (it is). jarvis.py starts Ollama if it is not running.
"""
import json
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # the whisper model is already downloaded; never wait on the network

OLLAMA = "http://127.0.0.1:11434"
OLLAMA_EXE = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
LLM = "qwen3.5:4b"                    # qwen3:4b ignores think=false and reads out its reasoning
WHISPER = "base"                      # already downloaded; small enough to run on the CPU in well under a second
IST = timezone(timedelta(hours=5, minutes=30))
MAX_ANSWER_CHARS = 300                # about 20 s of speech; Voice Monkey allows 2,500
HISTORY_TURNS = 4                     # remembers the last few exchanges so follow-ups make sense

SYSTEM = (
    "You are Jarvis, a home assistant speaking out loud through a speaker. "
    "The person talking to you is your owner; speak directly to him as 'you' and call him 'sir'. "
    "Never talk about him in the third person. "
    "Answer in ONE short sentence, at most 25 words. "
    "Plain text only: no lists, markdown, emoji or symbols. Calm, helpful, lightly witty. "
    "You cannot switch or control anything yourself: light commands are handled by another system before you. "
    "Never say you turned something on, off or changed it. If asked to control something you cannot, say you cannot do that yet. "
    "Do not invent facts or stories. If you do not know something live (weather, news, his schedule), "
    "say briefly that you cannot see it yet. "
    "Current date and time in India: {now}."
)

_whisper = None
_history = []


def ollama_up():
    try:
        urllib.request.urlopen(OLLAMA + "/", timeout=2)
        return True
    except Exception:
        return False


def start_ollama():
    """Starts the Ollama server if needed and loads the model, so the first question is not slow."""
    if not ollama_up() and os.path.isfile(OLLAMA_EXE):
        subprocess.Popen([OLLAMA_EXE, "serve"], creationflags=0x08000000,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            if ollama_up():
                break
            time.sleep(1)
    _chat([{"role": "user", "content": "hi"}], max_tokens=1)      # loads it into memory (~60 s the first time)


def load_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(WHISPER, device="cpu", compute_type="int8", cpu_threads=4)
    return _whisper


def transcribe(pcm16):
    """pcm16: raw 16 kHz mono int16 bytes. Returns the text."""
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768
    segments, _ = load_whisper().transcribe(audio, language="en", beam_size=1, vad_filter=False,
                                            without_timestamps=True, initial_prompt="Jarvis,")
    return " ".join(s.text.strip() for s in segments).strip()


def after_wake_word(text):
    """The question with the wake word (and anything before it) removed. "" if nothing was asked."""
    m = re.search(r"\bjarv\w*[\s,.!?]*", text, re.I)
    rest = text[m.end():] if m else text
    return rest.strip(" ,.!?")


def _chat(messages, max_tokens=70):
    body = {"model": LLM, "stream": False, "think": False, "keep_alive": "2h",
            "messages": messages, "options": {"num_predict": max_tokens, "temperature": 0.6}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["message"]["content"]


def clean_for_speech(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"[*_#`>\[\]]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_ANSWER_CHARS:                          # cut at a sentence end where possible
        cut = text[:MAX_ANSWER_CHARS]
        text = cut[:cut.rfind(".") + 1] if "." in cut[60:] else cut.rsplit(" ", 1)[0] + "."
    return text


def answer(question):
    now = datetime.now(IST).strftime("%A %d %B %Y, %I:%M %p")
    messages = [{"role": "system", "content": SYSTEM.format(now=now)}]
    messages += _history[-HISTORY_TURNS * 2:]
    messages.append({"role": "user", "content": question})
    reply = clean_for_speech(_chat(messages)) or "Sorry, sir, I lost my train of thought."
    _history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": reply}])
    return reply
