"""
Jarvis: say "Jarvis, I'm back" and the strip pulses cyan like Jarvis talking, while the Echo answers.

  py smartcam/jarvis.py           listen (Ctrl+C to stop)
  py smartcam/jarvis.py --test    run the reply once without listening

Speech is recognised on the laptop (Vosk, offline); nothing you say leaves the laptop.
The Echo answer needs VOICEMONKEY_TOKEN in smartcam/.env; it speaks on the JARVIS speaker in the Brian voice. Without it, the laptop speaks instead.
"""
import argparse
import asyncio
import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lights                        # noqa: E402  (also adds the library folder)
import echo                          # noqa: E402
import sounddevice as sd             # noqa: E402
from vosk import KaldiRecognizer, Model, SetLogLevel   # noqa: E402

MODEL = os.path.join(HERE, "models", "vosk-model-small-en-us-0.15")
RATE = 16000
# Only these phrases are listened for, which makes recognition far more reliable than open dictation.
PHRASES = ["jarvis i'm back", "jarvis i am back", "jarvis", "[unk]"]
TALK_HUE = 190                       # cyan
TALK_SECONDS = 4.5
ECHO_DELAY = 2.5                     # the Echo starts speaking about this long after the request (Amazon's delay)
GREETINGS = [
    "Welcome back, sir. Lights are on.",
    "Good to have you back, sir. All systems are online.",
    "Welcome home, sir. I have taken the liberty of turning on the lights.",
]


def is_wake(text):
    words = text.split()
    return "jarvis" in words and "back" in words


async def talk_pulse(strip, wait=0.0):
    """Dim cyan while Jarvis "thinks", then irregular quick pulses like a voice, then a steady glow."""
    loop = asyncio.get_running_loop()
    await strip.set().on().brightness(10).hue_saturation(TALK_HUE, 90).send(strip)
    await asyncio.sleep(wait)
    end = loop.time() + TALK_SECONDS
    while loop.time() < end:
        await strip.set_brightness(random.choice([15, 35, 60, 85, 100]))
        await asyncio.sleep(random.uniform(0.12, 0.22))
    await strip.set_brightness(70)


def speak_on_laptop(line):
    ps = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.Speak('{line}')")
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


async def respond(strip):
    line = random.choice(GREETINGS)
    print("Jarvis:", line, flush=True)
    on_echo = echo.say(line, on_fail=lambda: speak_on_laptop(line))
    if not on_echo:
        speak_on_laptop(line)
    try:
        await asyncio.sleep(ECHO_DELAY - 1.5 if on_echo else 0)   # walk-in fade takes ~1.5 s to come back on
        await lights.apply(strip, "welcome")                      # same fade as walking in
    except Exception as e:
        print("light error:", type(e).__name__, flush=True)


async def listen():
    SetLogLevel(-1)
    rec = KaldiRecognizer(Model(MODEL), RATE, json.dumps(PHRASES))
    strip = await lights.connect()
    blocks = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def on_audio(data, frames, t, status):
        loop.call_soon_threadsafe(blocks.put_nowait, bytes(data))

    print('Listening. Say "Jarvis, I\'m back". Ctrl+C to stop.', flush=True)
    with sd.RawInputStream(device=lights.laptop_mic(), samplerate=RATE, blocksize=4000, dtype="int16", channels=1, callback=on_audio):
        while True:
            data = await blocks.get()
            if rec.AcceptWaveform(data):
                text = json.loads(rec.Result()).get("text", "")
                if text and text != "[unk]":
                    print("heard:", text, flush=True)
                if is_wake(text):
                    while not blocks.empty():
                        blocks.get_nowait()
                    try:
                        await respond(strip)
                    except Exception:
                        strip = await lights.connect()
                        await respond(strip)


async def test():
    await respond(await lights.connect())
    await asyncio.sleep(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--test", action="store_true")
    try:
        asyncio.run(test() if p.parse_args().test else listen())
    except KeyboardInterrupt:
        pass
