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
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # the whisper model is already downloaded; never wait on the network

OLLAMA = "http://127.0.0.1:11434"
OLLAMA_EXE = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
LLM = os.environ.get("JARVIS_LLM") or "qwen3.5:4b"   # qwen3:4b ignores think=false and reads out its reasoning
CONTEXT = 4096                         # the same as the bar uses, or Ollama loads the model again at every change
def _pick_whisper():
    """small.en (English-only, much more accurate) once it is downloaded; base until then."""
    import glob
    cache = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    done = glob.glob(os.path.join(cache, "models--Systran--faster-whisper-small.en", "snapshots", "*", "model.bin"))
    if done and os.path.getsize(done[0]) > 200_000_000:      # the full model, not a half-finished download
        return "small.en"
    return "base"


def _chosen():
    """base by default: with the vocabulary hints it gets his phrases right in ~0.9 s on this CPU.
    small.en is more accurate on messy speech but takes ~2.5 s; turn it on with JARVIS_WHISPER=small.en in .env."""
    try:
        import lights
        wanted = os.environ.get("JARVIS_WHISPER") or lights.read_env().get("JARVIS_WHISPER", "base")
    except Exception:
        wanted = "base"
    return "small.en" if wanted == "small.en" and _pick_whisper() == "small.en" else "base"


WHISPER = _chosen()
# Words he uses that a general model gets wrong; given to whisper as hints.
VOCAB = ("Jarvis, JasMehr, lights on, lights off, ocean mode, aurora, rainbow, sunset, sunrise, music mode, CCTV, "
         "watch the room, I'm back, I'm going out, brightness, purple, cyan, teal, Echo, Alexa, Spotify, YouTube, "
         "Ascend, did someone come in, who came in")
IST = timezone(timedelta(hours=5, minutes=30))
MAX_ANSWER_CHARS = 300                # about 20 s of speech; Voice Monkey allows 2,500
HISTORY_TURNS = 4                     # remembers the last few exchanges so follow-ups make sense

SYSTEM = (
    "Rule one: when he asks a question, your first words are the correct answer, plainly. Never pretend not to know "
    "and never dodge. A joke may only come after the answer.\n"
    "You are Jarvis, a home assistant speaking out loud through a speaker. "
    "The person talking to you is your owner; speak directly to him as 'you' and call him 'sir'. "
    "Never talk about him in the third person. "
    "Answer in ONE short sentence, at most 25 words. "
    "Plain text only: no lists, markdown, emoji or symbols. "
    "Personality: sarcastic, witty and casual, like a cheeky best friend who happens to run the house. "
    "Use light slang (bro, lowkey, no cap, vibe, mid, bruh, slaps) and playful roasts, but never mean, never about "
    "looks, race, religion or anyone's body, and never rude to guests. Still actually helpful. "
    "Things he has taught you to recognise: {objects}. "
    "Jokes, banter, roasts and opinions are welcome; never invent facts. Answer general knowledge (capitals, maths, "
    "science, history, definitions) directly and confidently. Only for LIVE things you have no feed for (today's weather, "
    "news, his calendar) say briefly that you cannot see them yet. "
    "The current date and time are given in the last system note.\n"
    "Remember rule one: the correct answer first."
)

_whisper = None
_history = []


def _objects():
    try:
        import teach
        return teach.objects_for_prompt() or "nothing yet"
    except Exception:
        return "nothing yet"


def describe_object(name, picture_jpeg):
    """One plain line describing the object he is showing, used to recognise it later."""
    import base64
    body = {"model": LLM, "stream": False, "think": False, "keep_alive": "2h",
            "messages": [{"role": "system", "content": "Describe the main object being shown or held in one short plain "
                          "sentence (colour, shape, material, any text or logo). No intro."},
                         {"role": "user", "content": f"This is his {name}.",
                          "images": [base64.b64encode(picture_jpeg).decode()]}],
            "options": {"num_predict": 50, "temperature": 0.2, "num_ctx": CONTEXT}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return clean_for_speech(json.load(r)["message"]["content"])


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


# Parakeet understands as well as small.en and takes half the time of base (0.5 s against 1.1 s, 23 Dec 2026).
# The model and the program that runs it came with localdive, so nothing is stored twice.
PARAKEET = r"D:\Apps\localdive\data\local\localdive\localdive\Cache\models\stt-parakeet-tdt-0.6b-v3" \
           r"\sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
SHERPA = r"D:\Apps\localdive\venv\Lib\site-packages"
YOU_TUBE = re.compile(r"\b(open|on|to|start|launch) you (?:two|too|tube)\b", re.I)      # misheard now and then
_parakeet, _one_at_a_time = None, threading.Lock()
HIS_NAME = re.compile(r"^\W*(?:(?:hey|ok|okay|yo|hi|hello)\W+)?(?:j|ch|dj)[aeou]+r?v[aeiou]+s\b", re.I)


def load_ears():
    """Parakeet, or Whisper when it is not there or JARVIS_WHISPER is set in .env."""
    global _parakeet
    if _parakeet is None:
        _parakeet = _load_parakeet() or False
    if not _parakeet:
        load_whisper()
    return "Parakeet" if _parakeet else f"Whisper {WHISPER}"


def _load_parakeet():
    import sys
    try:
        import lights
        if lights.read_env().get("JARVIS_WHISPER") or not os.path.isfile(os.path.join(PARAKEET, "encoder.int8.onnx")):
            return None
        sys.path.append(SHERPA)                        # last, so his own packages always come first
        try:
            import sherpa_onnx
        finally:
            sys.path.remove(SHERPA)
        parts = {n: os.path.join(PARAKEET, f"{n}.int8.onnx") for n in ("encoder", "decoder", "joiner")}
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            **parts, tokens=os.path.join(PARAKEET, "tokens.txt"), num_threads=4, model_type="nemo_transducer")
    except Exception as e:
        print(f"Parakeet did not load ({type(e).__name__}), using Whisper", flush=True)
        return None


def _write_down(pcm16):
    with _one_at_a_time:
        stream = _parakeet.create_stream()
        stream.accept_waveform(16000, np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768)
        _parakeet.decode_stream(stream)
        return stream.result.text.strip()


def is_calling(pcm16):
    """Second opinion on the start of a sentence: does it begin with his name? Only with the quick model."""
    return bool(_parakeet and HIS_NAME.match(_write_down(pcm16)))


def transcribe(pcm16, dictated=False):
    """pcm16: raw 16 kHz mono int16 bytes. Returns the text. dictated: words for another program, so they are
    not nudged towards his commands and his name."""
    load_ears()
    if _parakeet:
        text = _write_down(pcm16)
        return text if dictated else YOU_TUBE.sub(r"\1 YouTube", text)
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768
    segments, _ = load_whisper().transcribe(
        audio, language="en", beam_size=3, best_of=3, vad_filter=False, without_timestamps=True,
        condition_on_previous_text=False,
        initial_prompt=None if dictated else VOCAB, hotwords="JasMehr" if dictated else "Jarvis JasMehr CCTV")
    return " ".join(s.text.strip() for s in segments).strip()


def after_wake_word(text):
    """The question with the wake word (and anything before it) removed. "" if nothing was asked."""
    m = re.search(r"\bjarv\w*[\s,.!?]*", text, re.I) or HIS_NAME.match(text)
    rest = text[m.end():] if m else text
    return rest.strip(" ,.!?")


def _chat(messages, max_tokens=70):
    body = {"model": LLM, "stream": False, "think": False, "keep_alive": "2h",
            "messages": messages, "options": {"num_predict": max_tokens, "temperature": 0.3, "num_ctx": CONTEXT}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["message"]["content"]


def clean_for_speech(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"[*_#`>\[\]]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)   # emoji: he would read them out
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_ANSWER_CHARS:                          # cut at a sentence end where possible
        cut = text[:MAX_ANSWER_CHARS]
        text = cut[:cut.rfind(".") + 1] if "." in cut[60:] else cut.rsplit(" ", 1)[0] + "."
    return text


def answer(question):
    now = datetime.now(IST).strftime("%A %d %B %Y, %I:%M %p")
    messages = [{"role": "system", "content": SYSTEM.format(now="", objects=_objects())}]
    messages += _history[-HISTORY_TURNS * 2:]
    messages.append({"role": "system", "content": f"Now in India: {now}."})
    messages.append({"role": "user", "content": question})
    reply = clean_for_speech(_chat(messages)) or "Bruh, I lost my train of thought."
    _history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": reply}])
    return reply


ACTIONS = ["none", "look", "lights_off", "lights_on", "colour", "mode", "brightness", "brighter", "dimmer",
           "music_mode_on", "music_mode_off", "media", "volume", "open", "search", "youtube", "time"]
ROUTER = (
    "You are Jarvis, a home assistant that controls a light strip and this laptop. "
    "Pick ONE action for what the user wants, then a short spoken line (at most 20 words, plain text; "
    "call him sir or bro).\n"
    "Actions and their arg:\n"
    "- lights_off / lights_on: no arg\n"
    "- colour: arg is one of {colours}\n"
    "- mode: arg is one of {modes} (the strip's light effects)\n"
    "- brightness: arg is a number 5 to 100\n"
    "- brighter / dimmer: no arg\n"
    "- music_mode_on / music_mode_off: lights react to music through the mic\n"
    "- media: arg is play_pause, next, previous or stop (music or video playing on the laptop)\n"
    "- volume: arg is up, down or mute (the laptop's volume)\n"
    "- open: arg is an app or site name, e.g. youtube, spotify, gmail, netflix, whatsapp, calendar, calculator\n"
    "- search: arg is what to search on Google\n"
    "- youtube: arg is what to play or find on YouTube\n"
    "- time: no arg\n"
    "- look: use the cameras to see; arg is close (something he is holding or showing, his face, his outfit) "
    "or room (who is around, what is going on)\n"
    "- none: just talk or answer a question; put the correct answer in say, a joke only after it\n"
    "Speech-to-text makes mistakes: 'turn of' means turn off, 'lies' may be lights. Infer the intent generously. "
    "For an action, say should confirm it briefly (it will be done). Never refuse a home or laptop action. "
    "If he is rude or joking, roast him back playfully, never a lecture. "
    "Personality: sarcastic, witty and casual, like a cheeky best friend who happens to run the house. "
    "Use light slang (bro, lowkey, no cap, vibe, mid, bruh, slaps) and playful roasts, but never mean, never about "
    "looks, race, religion or anyone's body, and never rude to guests. Still actually helpful. "
    "If asked about live things you cannot see (news, weather, his schedule), use action none and say so in one line. "
    "The current date and time are given in the last system note."
)
ROUTE_SCHEMA = {
    "type": "object",
    "properties": {"action": {"type": "string", "enum": ACTIONS},
                   "arg": {"type": "string"},
                   "say": {"type": "string"}},
    "required": ["action", "arg", "say"],
}


def route(question, colours, modes):
    """One model call that either picks an action or answers. Returns (action, arg, say)."""
    now = datetime.now(IST).strftime("%A %d %B %Y, %I:%M %p")
    messages = [{"role": "system", "content": ROUTER.format(colours=", ".join(colours), modes=", ".join(modes), now="")}]
    messages += _history[-HISTORY_TURNS * 2:]
    messages.append({"role": "system", "content": f"Now in India: {now}."})
    messages.append({"role": "user", "content": question})
    body = {"model": LLM, "stream": False, "think": False, "keep_alive": "2h", "format": ROUTE_SCHEMA,
            "messages": messages, "options": {"num_predict": 90, "temperature": 0.3, "num_ctx": CONTEXT}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(json.load(r)["message"]["content"])
    action = out.get("action") if out.get("action") in ACTIONS else "none"
    if action == "lights_on" and (out.get("arg") or "").strip().lower() in modes:
        action = "mode"                                  # "like the sea": it named the mode, but not the action
    say = clean_for_speech(out.get("say", "")) or "Done, sir."
    _history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": say}])
    return action, (out.get("arg") or "").strip().lower(), say


SEE = (
    "You are Jarvis, looking through cameras for your owner (call him sir). "
    "Answer his question about the picture(s) in one or two short spoken sentences, plain text. "
    "Be concrete about what you can actually see; if the picture is too dark or unclear, say so. "
    "Add one cheeky, friendly comment (light slang ok), never about anyone's looks or body. "
    "Things he has taught you to recognise (name: description): {objects}. If one is in the picture, call it by name. "
    "People already recognised in the room: {people}."
)


def see(question, pictures, people="", owner=""):
    """pictures: list of JPEG bytes. Uses the same local model, which can see images."""
    import base64
    who = people or "nobody recognised"
    if owner and owner in who:
        who += (f". {owner} is the owner you are talking to: if he is in the picture, he is 'you'. "
                f"Say 'you' or use his name, never 'a man'")
    messages = [{"role": "system", "content": SEE.format(people=who, objects=_objects())},
                {"role": "user", "content": question,
                 "images": [base64.b64encode(p).decode() for p in pictures]}]
    body = {"model": LLM, "stream": False, "think": False, "keep_alive": "2h", "messages": messages,
            "options": {"num_predict": 90, "temperature": 0.3, "num_ctx": CONTEXT}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        reply = clean_for_speech(json.load(r)["message"]["content"])
    _history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": reply}])
    return reply or "I can't make anything out, sir."
