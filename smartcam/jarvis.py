"""
Jarvis: say "Jarvis" and a question. The laptop transcribes it (faster-whisper), the local Qwen model answers
(Ollama), and the Echo speaks the answer while the strip flickers. "Jarvis, I'm back" still gives a greeting.

  py smartcam/jarvis.py           listen (Ctrl+C to stop)
  py smartcam/jarvis.py --test    run the reply once without listening

Speech is recognised on the laptop (Vosk, offline); nothing you say leaves the laptop.
The laptop answers in Ascend's ElevenLabs Jarvis voice, from clips recorded once with --record
(needs a network that allows ElevenLabs; college Wi-Fi blocks it). Until then it uses the Windows voice.
  py smartcam/jarvis.py --record  record the greetings once
"""
import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lights                        # noqa: E402  (also adds the library folder)
import echo                          # noqa: E402
import brain                         # noqa: E402
import sounddevice as sd             # noqa: E402
from vosk import KaldiRecognizer, Model, SetLogLevel   # noqa: E402

MODEL = os.path.join(HERE, "models", "vosk-model-small-en-us-0.15")
RATE = 16000
# Only these phrases are listened for, which makes recognition far more reliable than open dictation.
# "jarvis" plus a few hundred everyday words: ordinary speech matches these instead of being forced
# onto "jarvis" (which is what happened when the list held only the wake phrases).
COMMON = """the be to of and a in that have i it for not on with he as you do at this but his by from they we say
her she or an will my one all would there their what so up out if about who get which go me when make can like
time no just him know take people into year your good some could them see other than then now look only come its
over think also back after use two how our work first well way even new want because any these give day most us
is are was were been has had did does doing done said says going gone got okay ok yes yeah no hey hello hi please
thanks thank sorry right left lights light turn on off open close start stop play pause music song next louder
quieter volume up down home room door phone call text message today tomorrow tonight morning evening night week
what's where's how's let's i'm you're it's that's don't can't won't didn't isn't am bro man dude nice cool fine
class college exam study read write test sir mate wait hold one two three four five six seven eight nine ten
here there this those car bus food eat drink water coffee tea sleep bed late early still really very much more less
show tell ask find check set put keep need help tired busy free ready done finished""".split()
PHRASES = sorted(set(COMMON)) + ["jarvis", "[unk]"]
WAKE_CONFIDENCE = 0.85              # how sure the recogniser must be that the word really was "jarvis"
TALK_HUE = 0                         # red, same as walking in
TALK_SECONDS = 4.5
COOLDOWN = 12.0                      # ignore "Jarvis" this long after a reply, so replies never stack up on the Echo
ECHO_DELAY = float(lights.read_env().get("ECHO_DELAY", 0.8))   # Echo starts talking this long after Voice Monkey confirms (tune in .env)
GREETINGS = [
    "Welcome back, sir. Lights are on.",
    "Good to have you back, sir. All systems are online.",
    "Welcome home, sir. I have taken the liberty of turning on the lights.",
]


def is_wake(result):
    """True if a finished phrase contains a confident "jarvis"."""
    return any(w.get("word") == "jarvis" and w.get("conf", 0) >= WAKE_CONFIDENCE
               for w in result.get("result", []))


async def talk_pulse(strip, seconds, wait=0.0):
    """Dim while Jarvis "thinks", then quick uneven flicker for as long as he speaks, then steady red."""
    loop = asyncio.get_running_loop()
    await strip.set().on().brightness(10).hue_saturation(TALK_HUE, 100).send(strip)
    await asyncio.sleep(wait)
    end = loop.time() + seconds
    while loop.time() < end:
        await strip.set_brightness(random.choice([15, 35, 60, 85, 100]))
        await asyncio.sleep(random.uniform(0.12, 0.22))
    await strip.set_brightness(100)


def speech_seconds(line):
    """How long the line takes to say: from the recorded clip if there is one, else ~14 characters a second."""
    path = clip_path(line)
    if os.path.isfile(path):
        return os.path.getsize(path) * 8 / 64000          # clips are 64 kbps mp3
    return len(line) / 14


VOICE_DIR = os.path.join(HERE, "voice")
ASCEND_ENV = "C:/Users/jasme/antigravity/Ascend-live/.env"
ASCEND_VOICE = "onwK4e9ZLuTAKqWW03F9"   # Daniel, British: Ascend's first Jarvis voice (override with JARVIS_VOICE_ID)


def clip_path(line):
    import hashlib
    return os.path.join(VOICE_DIR, hashlib.sha1(line.encode()).hexdigest()[:12] + ".mp3")


def eleven_key():
    key = lights.read_env().get("ELEVENLABS_API_KEY")
    if not key and os.path.isfile(ASCEND_ENV):
        with open(ASCEND_ENV, encoding="utf-8") as f:
            for row in f:
                if row.startswith("ELEVENLABS_API_KEY="):
                    key = row.split("=", 1)[1].strip().strip('"')
    return key


def record_clips():
    """Records every greeting once in Ascend's ElevenLabs voice. Needs a network that allows ElevenLabs."""
    import niquests
    http = niquests.Session()
    key = eleven_key()
    if not key:
        sys.exit("No ElevenLabs key found (ELEVENLABS_API_KEY in smartcam/.env or Ascend's .env)")
    voice = lights.read_env().get("JARVIS_VOICE_ID", ASCEND_VOICE)
    os.makedirs(VOICE_DIR, exist_ok=True)
    for line in GREETINGS:
        path = clip_path(line)
        if os.path.isfile(path):
            continue
        # niquests, not urllib: some networks cut plain Python TLS to ElevenLabs but let this through
        r = http.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_64",
                      json={"text": line, "model_id": "eleven_flash_v2_5"},
                      headers={"xi-api-key": key}, timeout=30)
        if r.status_code != 200:
            sys.exit(f"ElevenLabs said {r.status_code}: {r.text[:200]}")
        with open(path, "wb") as f:
            f.write(r.content)
        print("recorded:", line)


def play_clip(path):
    ps = ("Add-Type -AssemblyName PresentationCore; "
          "$p = New-Object System.Windows.Media.MediaPlayer; "
          f"$p.Open([uri]'{path}'); $p.Play(); Start-Sleep 1; "
          "while ($p.Position -lt $p.NaturalDuration.TimeSpan) { Start-Sleep -Milliseconds 200 }")
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


def speak_on_laptop(line):
    if os.path.isfile(clip_path(line)):
        play_clip(clip_path(line))
        return
    ps = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.Speak([Console]::In.ReadToEnd())")
    p = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], stdin=subprocess.PIPE,
                         creationflags=0x08000000)
    p.stdin.write(line.encode("utf-8"))
    p.stdin.close()


async def get_strip():
    try:
        return await lights.connect()
    except Exception as e:
        print("lights unavailable:", str(e)[:80], flush=True)
        return None


async def respond(strip, line=None):
    """Says line (a greeting if None) on the Echo with the light flicker.
    The Echo request goes out first; the strip is found in parallel, so a missing strip never delays the voice.
    Returns (strip, seconds the Echo will still be talking)."""
    t0 = time.time()
    line = line or random.choice(GREETINGS)
    echo_job = asyncio.create_task(asyncio.to_thread(echo.say_now, line))   # Echo speaks it in the Jarvis voice
    if strip is None:
        try:
            strip = await asyncio.wait_for(get_strip(), 3)
        except asyncio.TimeoutError:
            print("lights unavailable: not found within 3 s", flush=True)
    on_echo = await echo_job
    sent = time.time() - t0
    print(f"Jarvis: {line}  (echo {'sent' if on_echo else 'failed'} in {sent:.1f} s)", flush=True)
    if not on_echo:
        speak_on_laptop(line)                                # Echo unreachable: the laptop says it, instantly
    seconds = echo.speak_seconds(line) if on_echo else speech_seconds(line)
    wait = ECHO_DELAY if on_echo else 0.3
    if strip is None:
        return None, wait + seconds
    try:
        await talk_pulse(strip, seconds, wait)
    except Exception as e:
        print("light error:", type(e).__name__, flush=True)
        return None, 0.0
    return strip, 0.0


GREETING_WORDS = {"i'm back", "im back", "i am back", "i'm home", "i am home", "back", "home", ""}
QUESTION_SILENCE = 0.8                 # stop recording the question after this much quiet
QUESTION_MAX = 8.0                     # never record longer than this


def rms(chunk):
    import numpy as np
    a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) if len(a) else 0.0


async def thinking_glow(strip):
    """Slow dim breathing while the local model is thinking."""
    try:
        await strip.set().on().brightness(10).hue_saturation(TALK_HUE, 100).send(strip)
        level = 10
        while True:
            level = 30 if level == 10 else 10
            await strip.set_brightness(level)
            await asyncio.sleep(0.6)
    except asyncio.CancelledError:
        pass
    except Exception:
        pass


async def handle(strip, phrase_audio, blocks, noise):
    """Records the rest of the question, transcribes it, answers it. Returns (strip, busy seconds)."""
    t0 = time.time()
    audio, quiet, start = bytearray(phrase_audio), 0.0, time.time()
    while time.time() - start < QUESTION_MAX:
        try:
            chunk = await asyncio.wait_for(blocks.get(), 1)
        except asyncio.TimeoutError:
            break
        audio += chunk
        quiet = quiet + 0.1 if rms(chunk) < max(400, noise * 3) else 0.0
        if quiet >= QUESTION_SILENCE:
            break
    heard = await asyncio.to_thread(brain.transcribe, bytes(audio))
    question = brain.after_wake_word(heard)
    print(f"  you said: {heard!r}  ({time.time() - t0:.1f} s)", flush=True)
    if question.lower().strip(" .!?") in GREETING_WORDS:
        return await respond(strip)
    if strip is None:
        try:
            strip = await asyncio.wait_for(get_strip(), 2)
        except asyncio.TimeoutError:
            pass
    glow = asyncio.create_task(thinking_glow(strip)) if strip else None
    t1 = time.time()
    try:
        reply = await asyncio.to_thread(brain.answer, question)
    except Exception as e:
        print("brain error:", type(e).__name__, str(e)[:100], flush=True)
        reply = "Sorry, sir, my thinking module is offline."
    if glow:
        glow.cancel()
    print(f"  answer in {time.time() - t1:.1f} s, {time.time() - t0:.1f} s since you stopped", flush=True)
    return await respond(strip, reply)


async def listen():
    SetLogLevel(-1)
    print("Loading speech and thinking models...", flush=True)
    await asyncio.to_thread(brain.load_whisper)
    await asyncio.to_thread(brain.start_ollama)
    rec = KaldiRecognizer(Model(MODEL), RATE, json.dumps(PHRASES))
    rec.SetWords(True)                   # per-word confidence, so loose matches are ignored
    strip = await get_strip()            # keeps listening even if the strip is not on this Wi-Fi
    await asyncio.to_thread(echo.warm_up)

    async def keep_warm():
        while True:
            await asyncio.sleep(45)
            await asyncio.to_thread(echo.warm_up)
    asyncio.create_task(keep_warm())
    blocks = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def on_audio(data, frames, t, status):
        loop.call_soon_threadsafe(blocks.put_nowait, bytes(data))

    print('Listening. Say "Jarvis" and a question. Ctrl+C to stop.', flush=True)
    with sd.RawInputStream(device=lights.laptop_mic(), samplerate=RATE, blocksize=1600, dtype="int16", channels=1, callback=on_audio):
        busy_until, phrase, noise = 0.0, bytearray(), 300.0
        while True:
            data = await blocks.get()
            level = rms(data)
            if level < noise * 2:
                noise = noise * 0.98 + level * 0.02          # slowly tracks the room's background noise
            phrase += data
            phrase = phrase[-RATE * 2 * 10:]               # keep the last 10 s of the current phrase
            if not rec.AcceptWaveform(data):
                continue                           # wait for a finished phrase: partials have no confidence
            result = json.loads(rec.Result())
            text = result.get("text", "")
            said, phrase = bytes(phrase), bytearray()
            if text and text != "[unk]":
                print("  hearing:", text, flush=True)
            if is_wake(result) and time.time() > busy_until:
                print("heard:", text, flush=True)
                strip, busy = await handle(strip, said, blocks, noise)
                busy_until = time.time() + busy + 1.0          # ignore the Echo's own voice
                while not blocks.empty():
                    blocks.get_nowait()
                rec.Reset()


async def test():
    await respond(None)
    await asyncio.sleep(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--test", action="store_true")
    p.add_argument("--record", action="store_true", help="record the greetings in Ascend's voice")
    a = p.parse_args()
    if a.record:
        record_clips()
        sys.exit()
    try:
        asyncio.run(test() if a.test else listen())
    except KeyboardInterrupt:
        pass
