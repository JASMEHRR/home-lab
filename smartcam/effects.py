"""
Light engine for the L900 strip: cool colours, smooth breathing, and looping modes.
One animation runs at a time; starting anything new (a mode, a colour, off) stops the old one.

Wi-Fi bulbs take about 8 commands a second, so animations step every 0.12 to 0.4 s along smooth
curves rather than jumping, which is what made the old talking effect look flickery.
"""
import asyncio
import math
import random

import lights

# Cool palette (hue 0-360, saturation 0-100). No reds by design.
COLOURS = {
    "ice": (190, 35), "cyan": (185, 90), "teal": (170, 85), "mint": (150, 60), "green": (130, 80),
    "sky": (200, 75), "blue": (220, 95), "indigo": (245, 90), "violet": (270, 80), "purple": (280, 85),
    "lavender": (265, 40), "magenta": (300, 75), "pink": (320, 55),
}
WHITES = {"white": 5000, "cool white": 6500, "daylight": 6500, "warm white": 2900, "warm": 2900}
JARVIS = COLOURS["cyan"]                # Jarvis's own colour, like the Ascend / Glass Home orb


def _clamp(v, lo=1, hi=100):
    return max(lo, min(hi, int(round(v))))


class Effects:
    def __init__(self):
        self.strip = None
        self.task = None
        self.mode = "off"
        self.colour = JARVIS
        self.brightness = 80
        self.is_on = False

    # ------------------------------------------------------------ connection
    async def ensure(self, timeout=3):
        if self.strip is None:
            try:
                self.strip = await asyncio.wait_for(lights.connect(), timeout)
            except Exception as e:
                print("lights unavailable:", str(e)[:80], flush=True)
                self.strip = None
        return self.strip is not None

    async def _send(self, hue=None, sat=None, bri=None, temp=None, on=True):
        s = self.strip
        if s is None:
            return
        try:
            if not on:
                await s.off()
                return
            req = s.set().on()
            if bri is not None:
                req = req.brightness(_clamp(bri))
            if temp is not None:
                req = req.color_temperature(int(temp))
            elif hue is not None:
                req = req.hue_saturation(int(hue) % 360, _clamp(sat, 0, 100))
            await req.send(s)
        except Exception as e:
            print("light error:", type(e).__name__, flush=True)
            self.strip = None

    async def _bri(self, level):
        try:
            await self.strip.set_brightness(_clamp(level))
        except Exception as e:
            print("light error:", type(e).__name__, flush=True)
            self.strip = None

    # ------------------------------------------------------------ animation control
    def _stop(self):
        if self.task and not self.task.done():
            self.task.cancel()
        self.task = None

    def _run(self, coro):
        self._stop()
        self.task = asyncio.create_task(coro)
        return self.task

    # ------------------------------------------------------------ steady states
    async def off(self):
        if not await self.ensure():
            return False
        self._stop()
        await self._send(on=False)
        self.is_on, self.mode = False, "off"
        return True

    async def on(self):
        if not await self.ensure():
            return False
        self._stop()
        await self._send(*self.colour, bri=self.brightness)
        self.is_on, self.mode = True, "on"
        return True

    async def colour_named(self, name):
        if not await self.ensure():
            return False
        self._stop()
        if name in WHITES:
            await self._send(temp=WHITES[name], bri=self.brightness)
        else:
            self.colour = COLOURS[name]
            await self._send(*self.colour, bri=self.brightness)
        self.is_on, self.mode = True, name
        return True

    async def set_brightness(self, level):
        if not await self.ensure():
            return False
        self.brightness = _clamp(level, 5, 100)
        if self.task is None:                       # modes keep their own brightness curve
            await self._send(*self.colour, bri=self.brightness)
        self.is_on = True
        return True

    # ------------------------------------------------------------ Jarvis effects
    async def breathe(self, seconds, colour=JARVIS, low=25, high=100, period=1.6):
        """Smooth sine breathing, like the strip's own on/off fade, then settles at high."""
        await self._send(*colour, bri=low)
        loop = asyncio.get_running_loop()
        start = loop.time()
        while loop.time() - start < seconds:
            t = loop.time() - start
            level = low + (high - low) * (0.5 - 0.5 * math.cos(2 * math.pi * t / period))
            await self._bri(level)
            await asyncio.sleep(0.13)
        await self._bri(high)

    async def talk(self, seconds, wait=0.0):
        """While Jarvis speaks: slow cyan breathing for the length of the reply, then back to what was on before."""
        if not await self.ensure():
            return
        before = (self.mode, self.colour, self.brightness, self.is_on)

        async def go():
            await self._send(*JARVIS, bri=30)
            await asyncio.sleep(wait)
            await self.breathe(seconds, JARVIS, low=35, high=100, period=1.4)
        try:
            await self._run(go())
        except asyncio.CancelledError:
            return                                  # a command took over the strip mid-reply
        await self.restore(before)

    async def restore(self, before):
        mode, colour, bri, was_on = before
        self.colour, self.brightness = colour, bri
        if not was_on:
            await self.off()
        elif mode in MODES:
            await self.mode_named(mode)
        elif mode in WHITES:
            await self.colour_named(mode)
        else:
            await self._send(*colour, bri=bri)
            self.mode, self.is_on = mode, True

    async def thinking(self):
        """While the model thinks: a slow, low violet glow (like the orb's thinking colour)."""
        if not await self.ensure(timeout=2):
            return

        async def go():
            await self._send(*COLOURS["violet"], bri=15)
            loop = asyncio.get_running_loop()
            start = loop.time()
            while True:
                t = loop.time() - start
                await self._bri(15 + 25 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 1.8)))
                await asyncio.sleep(0.15)
        self._run(go())

    async def welcome(self):
        """Walking in: the strip's own fade out and back in, now in Jarvis cyan."""
        if not await self.ensure():
            return False
        self._stop()
        await self._send(on=False)
        await asyncio.sleep(1.2)
        await self._send(*JARVIS, bri=100)
        self.is_on, self.mode, self.colour = True, "on", JARVIS
        return True

    # ------------------------------------------------------------ music mode (fed by jarvis.py's mic)
    async def music_on(self):
        if not await self.ensure():
            return False
        import music
        self._stop()
        self.beats = music.BeatFinder(rate=16000, block=512)
        self.beat_hue, self.beat_bri, self.beat_sent, self.beat_busy = 0, 30, None, False
        self.is_on, self.mode = True, "music"
        return True

    def music_feed(self, now, samples):
        """samples: float32 mono 16 kHz, about 0.1 s. Called from the listening loop for every mic block."""
        import music
        beat_seen, loud = False, 0.0
        for i in range(0, len(samples) - 511, 512):
            b, loud = self.beats.feed(now, samples[i:i + 512])
            beat_seen = beat_seen or b
        if beat_seen:
            self.beat_hue = (self.beat_hue + 1) % len(music.HUES)
            self.beat_bri = 100
        else:
            self.beat_bri = max(15, self.beat_bri - 12)          # smooth fall between beats
        state = (music.HUES[self.beat_hue], max(10, int(self.beat_bri * (0.4 + 0.6 * loud))) // 5 * 5)
        if state != self.beat_sent and not self.beat_busy and self.strip is not None:
            self.beat_busy, self.beat_sent = True, state

            async def send():
                try:
                    await self._send(state[0], 95, bri=state[1])
                finally:
                    self.beat_busy = False
            asyncio.create_task(send())

    # ------------------------------------------------------------ looping modes
    async def mode_named(self, name):
        if not await self.ensure():
            return False
        self._run(MODES[name](self))
        self.is_on, self.mode = True, name
        return True


async def _drift(fx, hues, sat, bri_lo, bri_hi, seconds_per_colour, step=0.4):
    """Slowly glides between hues with a gentle brightness swell. Runs until cancelled."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    while True:
        t = (loop.time() - start) / seconds_per_colour
        i, f = int(t) % len(hues), t - int(t)
        a, b = hues[i], hues[(i + 1) % len(hues)]
        d = ((b - a + 540) % 360) - 180                    # shortest way round the colour wheel
        f = 0.5 - 0.5 * math.cos(math.pi * f)              # ease in and out
        swell = 0.5 - 0.5 * math.cos(2 * math.pi * (loop.time() - start) / (seconds_per_colour * 1.7))
        await fx._send(a + d * f, sat, bri=bri_lo + (bri_hi - bri_lo) * swell)
        await asyncio.sleep(step)


async def mode_ocean(fx):
    await _drift(fx, [185, 200, 220, 195], 85, 45, 90, 6)


async def mode_aurora(fx):
    await _drift(fx, [150, 175, 270, 300, 200], 80, 40, 95, 5)


async def mode_chill(fx):
    await _drift(fx, [220, 245, 260], 70, 15, 35, 9, step=0.6)


async def mode_night(fx):
    await fx._send(245, 85, bri=4)                         # deep indigo night light
    while True:
        await asyncio.sleep(3600)


async def mode_focus(fx):
    await fx._send(temp=6500, bri=100)
    while True:
        await asyncio.sleep(3600)


async def mode_party(fx):
    hues = [185, 280, 320, 220, 150, 300]
    while True:
        h = random.choice(hues)
        await fx._send(h, 95, bri=random.choice([60, 80, 100]))
        await asyncio.sleep(random.uniform(0.35, 0.6))


async def mode_movie(fx):
    await fx._send(240, 80, bri=8)
    while True:
        await asyncio.sleep(3600)


MODES = {"ocean": mode_ocean, "aurora": mode_aurora, "chill": mode_chill, "night": mode_night,
         "focus": mode_focus, "party": mode_party, "movie": mode_movie, "study": mode_focus}
