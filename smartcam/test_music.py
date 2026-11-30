import numpy as np

from music import BLOCK, RATE, BeatFinder


def block(kick):
    t = np.arange(BLOCK) / RATE
    hum = 0.01 * np.sin(2 * np.pi * 1000 * t)
    return hum + (0.5 * np.sin(2 * np.pi * 80 * t) if kick else 0)


def test_kicks_at_120_bpm_are_found():
    f, beats = BeatFinder(), 0
    blocks_per_beat = round(0.5 * RATE / BLOCK)
    for i in range(blocks_per_beat * 8):
        beat, _ = f.feed(i * BLOCK / RATE, block(i % blocks_per_beat == 0))
        beats += beat
    assert 6 <= beats <= 8


def test_silence_has_no_beats():
    f = BeatFinder()
    assert not any(f.feed(i * 0.023, np.zeros(BLOCK))[0] for i in range(100))
