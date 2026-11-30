"""
Music mode: listens through the mic and makes the Tapo L900 strip jump to a new colour on every beat,
fading down between beats. Play music near the laptop.

  py smartcam/music.py            run (Ctrl+C to stop)
  py smartcam/music.py --list     show microphones
  py smartcam/music.py --mic 3    use microphone number 3 from the list

Wi-Fi bulbs take about 8 commands a second at most, so very fast songs get every other beat.
"""
import argparse
import asyncio
import collections
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lights                        # noqa: E402  (also adds the library folder)
import numpy as np                   # noqa: E402
import sounddevice as sd             # noqa: E402

RATE = 22050
BLOCK = 512                          # about 23 ms of sound per reading
HUES = [185, 280, 220, 320, 160, 245, 200, 300]   # cool colours only
SEND_GAP = 0.12                      # never send faster than this
BEAT_GAP = 0.28                      # two beats at least this far apart (up to ~210 bpm)


class BeatFinder:
    """Spots beats from bass energy jumps. Pure maths, no audio device, so it can be tested."""

    def __init__(self, rate=RATE, block=BLOCK):
        self.rate = rate
        self.history = collections.deque(maxlen=max(10, int(rate / block)))   # about 1 s of bass energy
        self.last_beat = -1.0
        self.loud = 1e-6

    def feed(self, now, samples):
        spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
        freqs = np.fft.rfftfreq(len(samples), 1 / self.rate)
        bass = float(np.sum(spectrum[(freqs > 40) & (freqs < 180)] ** 2))
        level = float(np.sqrt(np.mean(samples ** 2)))
        self.loud = max(level, self.loud * 0.999)
        avg = np.mean(self.history) if self.history else bass
        self.history.append(bass)
        beat = (len(self.history) > 10 and bass > 1.5 * avg and bass > 1e-4
                and now - self.last_beat >= BEAT_GAP)
        if beat:
            self.last_beat = now
        return beat, min(1.0, level / self.loud)


async def run(mic):
    strip = await lights.connect()
    print("Connected. Play some music. Ctrl+C to stop.")
    finder = BeatFinder()
    blocks = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def on_audio(data, frames, t, status):
        loop.call_soon_threadsafe(blocks.put_nowait, data[:, 0].copy())

    hue_i, bright, last_send, beats = 0, 30, 0.0, 0
    sent_state = None
    with sd.InputStream(device=mic if mic is not None else lights.laptop_mic(), channels=1, samplerate=RATE, blocksize=BLOCK, callback=on_audio):
        while True:
            samples = await blocks.get()
            now = time.time()
            beat, loudness = finder.feed(now, samples)
            if beat:
                beats += 1
                hue_i = (hue_i + 1) % len(HUES)
                bright = 100
            else:
                bright = max(10, bright - 6)              # fade between beats
            if blocks.qsize() > 4 or now - last_send < SEND_GAP:
                continue
            state = (HUES[hue_i], max(5, int(bright * (0.4 + 0.6 * loudness))) // 5 * 5)
            if state == sent_state:
                continue
            try:
                await strip.set().on().brightness(state[1]).hue_saturation(state[0], 100).send(strip)
                sent_state, last_send = state, time.time()
            except Exception as e:
                print("light error:", type(e).__name__, flush=True)
                strip = await lights.connect()
            if beat:
                print(f"beat {beats}  colour {state[0]}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--list", action="store_true")
    p.add_argument("--mic", type=int)
    a = p.parse_args()
    if a.list:
        print(sd.query_devices())
    else:
        try:
            asyncio.run(run(a.mic))
        except KeyboardInterrupt:
            pass
