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


def _tone(freqs, note=0.07, gap=0.0, volume=0.08):
    out = []
    for f in freqs:
        t = np.arange(int(RATE * note)) / RATE
        env = np.minimum(1, t / 0.015) * np.exp(-t * 30)               # gentle attack, quick fade
        wave_ = np.sin(2 * np.pi * f * t)                               # pure, soft tone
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


START = _write("listen_start_v2.wav", _tone([660]))           # one soft tick: "listening"
STOP = _write("listen_stop_v2.wav", _tone([495]))            # one softer, lower tick: "got it"


READY = _write("jarvis_ready.wav", np.concatenate([_tone([523], note=0.11, volume=0.18), _tone([659], note=0.11, volume=0.18),
                                                   _tone([784], note=0.22, volume=0.2)]))   # rising C-E-G: "I'm awake"


def ready():
    """Played once when Jarvis has loaded and is listening (always on: it's how you know he's up with the screen off)."""
    winsound.PlaySound(READY, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def _on():
    """JARVIS_CHIMES=off in smartcam/.env turns the ticks off completely."""
    import lights
    return lights.read_env().get("JARVIS_CHIMES", "on").lower() not in ("off", "0", "no", "false")


def start():
    if not _on():
        return
    winsound.PlaySound(START, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def stop():
    if not _on():
        return
    winsound.PlaySound(STOP, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
