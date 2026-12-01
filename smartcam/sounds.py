"""
Short listening chimes played on the laptop: a soft rising two-note when Jarvis starts listening,
a falling two-note when he stops. Generated once into smartcam/sounds/ and played without waiting.
"""
import os
import wave
import winsound

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "sounds")
RATE = 44100


def _tone(freqs, note=0.09, gap=0.02, volume=0.35):
    out = []
    for f in freqs:
        t = np.arange(int(RATE * note)) / RATE
        env = np.minimum(1, t / 0.008) * np.exp(-t * 18)               # quick attack, soft decay
        wave_ = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t)
        out += [wave_ * env * volume, np.zeros(int(RATE * gap))]
    return np.concatenate(out)


def _write(name, samples):
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, name)
    if not os.path.isfile(path):
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


START = _write("listen_start.wav", _tone([880, 1320]))        # up: "I'm listening"
STOP = _write("listen_stop.wav", _tone([1175, 784]))          # down: "got it"


def start():
    winsound.PlaySound(START, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def stop():
    winsound.PlaySound(STOP, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
