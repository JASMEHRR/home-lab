"""
Light engine for the L900 strip, through python-kasa (one connection for everything).

- The strip's own built-in effects (the ones in the Tapo app): Ocean, Aurora, Rainbow, Sunrise, Sunset,
  Raindrop, Lightning, Spring, Icicle. Started with one command; the strip animates them itself.
- The strip's own smooth fades (transition in milliseconds), used for breathing and colour changes,
  so nothing steps or flickers.
- A few modes of our own (chill, night, focus, party, movie) and music mode fed from Jarvis's mic.
Cool colours only. Starting anything new stops whatever was running.
"""
import asyncio
import math
import random
import time

import lights


def fx_enabled():
    """The light effects switch (Settings, phone page, Ascend): Claude Code blinks and the talking flicker.
    Plain light commands (on, off, modes) work either way."""
    return lights.read_env().get("JARVIS_LIGHT_FX", "on").lower() != "off"


def set_fx(on):
    lights.save_env_value("JARVIS_LIGHT_FX", "on" if on else "off")
from kasa import Credentials, Discover, Module

COLOURS = {
    "ice": (190, 35), "cyan": (185, 90), "teal": (170, 85), "mint": (150, 60), "green": (130, 80),
    "sky": (200, 75), "blue": (220, 95), "indigo": (245, 90), "violet": (270, 80), "purple": (280, 85),
    "lavender": (265, 40), "magenta": (300, 75), "pink": (320, 55),
    # warm colours: only when he asks for them; never used for Jarvis's own effects
    "red": (0, 95), "coral": (10, 70), "orange": (25, 95), "amber": (38, 95), "yellow": (52, 90), "gold": (45, 85),
}
WHITES = {"white": 5000, "cool white": 6500, "daylight": 6500, "warm white": 2900, "warm": 2900}
JARVIS = COLOURS["cyan"]                 # Jarvis's own colour, like the Ascend / Glass Home orb

# Spoken name -> the strip's built-in effect name (as in the Tapo app)
BUILTIN = {"ocean": "Ocean", "oceanic": "Ocean", "aurora": "Aurora", "rainbow": "Rainbow", "sunrise": "Sunrise",
           "sunset": "Sunset", "raindrop": "Raindrop", "rain": "Raindrop", "lightning": "Lightning",
           "spring": "Spring", "icicle": "Icicle"}


def default():
    """His chosen everyday colour and brightness (JARVIS_DEFAULT in .env, e.g. "purple,100")."""
    raw = lights.read_env().get("JARVIS_DEFAULT", "purple,100")
    name, _, level = raw.partition(",")
    name = name.strip() if name.strip() in COLOURS or name.strip() in WHITES else "purple"
    try:
        level = max(5, min(100, int(level)))
    except ValueError:
        level = 100
    return name, level


def set_default(name, level):
    lights.save_env_value("JARVIS_DEFAULT", f"{name},{level}")


def _clamp(v, lo=1, hi=100):
    return max(lo, min(hi, int(round(v))))


class Effects:
    def __init__(self):
        self.dev = None
        self.task = None
        self.mode = "off"
        self.colour = JARVIS
        self.brightness = 80
        self.is_on = False
        self.effect_on = False

    @property
    def strip(self):                       # kept for callers that check "is the strip reachable"
        return self.dev

    # ------------------------------------------------------------ connection
    async def _connect(self):
        env = lights.read_env()
        creds = Credentials(env.get("TAPO_EMAIL", ""), env.get("TAPO_PASSWORD", ""))
        ip = env.get("TAPO_IP")
        if not ip:
            await lights.connect()          # finds the strip and saves TAPO_IP
            ip = lights.read_env().get("TAPO_IP")
        dev = await Discover.discover_single(ip, credentials=creds)
        await dev.update()
        return dev

    async def ensure(self, timeout=4):
        if self.dev is None:
            try:
                self.dev = await asyncio.wait_for(self._connect(), timeout)
            except Exception as e:
                print("lights unavailable:", (str(e) or type(e).__name__)[:80], flush=True)
                self.dev = None
        return self.dev is not None

    def _drop(self, e):
        print("light error:", (str(e) or type(e).__name__)[:80], flush=True)
        self.dev = None

    async def _effect_off(self):
        if self.effect_on:
            await self.dev.modules[Module.LightEffect].set_effect("Off")
            self.effect_on = False

    async def _send(self, hue=None, sat=None, bri=None, temp=None, on=True, fade=300):
        if self.dev is None:
            return
        try:
            light = self.dev.modules[Module.Light]
            if not on:
                await self._effect_off()
                await self.dev.turn_off(transition=fade)
                return
            await self._effect_off()
            if temp is not None:
                await light.set_color_temp(int(temp), brightness=_clamp(bri or self.brightness), transition=fade)
            elif hue is not None:
                await light.set_hsv(int(hue) % 360, _clamp(sat, 0, 100), _clamp(bri or self.brightness),
                                    transition=fade)
            elif bri is not None:
                await light.set_brightness(_clamp(bri), transition=fade)
        except Exception as e:
            self._drop(e)

    async def _bri(self, level, fade=300):
        await self._send(bri=level, fade=fade)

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
        await self._send(on=False, fade=1200)          # the strip's own soft fade out
        self.is_on, self.mode = False, "off"
        return self.dev is not None

    async def on(self):
        """Lights on in his default colour and brightness."""
        if not await self.ensure():
            return False
        name, level = default()
        self.brightness = level
        return await self.colour_named(name)

    async def colour_named(self, name):
        if not await self.ensure():
            return False
        self._stop()
        if name in WHITES:
            await self._send(temp=WHITES[name], bri=self.brightness, fade=800)
        else:
            self.colour = COLOURS[name]
            await self._send(*self.colour, bri=self.brightness, fade=800)
        self.is_on, self.mode = True, name
        return self.dev is not None

    async def set_brightness(self, level):
        if not await self.ensure():
            return False
        self.brightness = _clamp(level, 5, 100)
        if self.effect_on:                              # built-in effects keep running, just dimmer/brighter
            try:
                await self.dev.modules[Module.Light].set_brightness(self.brightness)
            except Exception as e:
                self._drop(e)
        elif self.task is None:
            await self._send(*self.colour, bri=self.brightness, fade=600)
        self.is_on = True
        return self.dev is not None

    # ------------------------------------------------------------ Jarvis effects
    async def breathe(self, seconds, colour=JARVIS, low=25, high=100, period=1.6):
        """Smooth breathing using the strip's own fades: two commands per breath, the strip glides between."""
        half = period / 2
        await self._send(*colour, bri=low, fade=200)
        end = time.time() + seconds
        up = True
        while time.time() < end:
            await self._bri(high if up else low, fade=int(half * 1000))
            up = not up
            await asyncio.sleep(half)
        await self._bri(high, fade=400)

    async def talk(self, seconds, wait=0.0):
        """While Jarvis speaks: a voice-like flicker in the current colour (quick, uneven brightness jumps, like
        syllables), then back to the usual brightness. Lights that are off stay off; built-in effects and music
        mode are left alone."""
        if not fx_enabled() or not await self.ensure():
            return
        await self.refresh()
        if self.effect_on or self.mode == "music":
            return
        was_off = not self.is_on
        if was_off:                                    # lights come on while he speaks, off again after
            name, level = default()
            self.brightness = level
            await self.colour_named(name)
        top = self.brightness
        levels = [max(8, int(top * f)) for f in (0.3, 0.5, 0.7, 0.85, 1.0)]

        async def go():
            await asyncio.sleep(wait)
            end = time.time() + seconds
            while time.time() < end:
                await self._bri(random.choice(levels), fade=40)        # tiny fade: lively, not harsh
                await asyncio.sleep(random.uniform(0.08, 0.14))        # faster, about as quick as the strip allows
            await self._bri(top, fade=400)
            if was_off:
                await asyncio.sleep(0.4)
                await self._send(on=False, fade=800)
                self.is_on, self.mode = False, "off"
        try:
            await self._run(go())
        except asyncio.CancelledError:
            pass

    def snapshot(self):
        return (self.mode, self.colour, self.brightness, self.is_on)

    async def restore(self, before):
        mode, colour, bri, was_on = before
        self.colour, self.brightness = colour, bri
        if not was_on:
            await self.off()
        elif mode in MODES:
            await self.mode_named(mode)
        elif mode in WHITES or mode in COLOURS:
            await self.colour_named(mode)
        elif mode == "music":
            await self.music_on()
        else:
            await self._send(*colour, bri=bri, fade=600)
            self.mode, self.is_on = mode, True

    async def thinking(self):
        """No light change while he thinks (he asked for calmer lights)."""
        return

    async def refresh(self):
        """Reads what the strip is really doing (on/off, brightness, built-in effect) before acting on it."""
        if self.dev is None:
            return
        try:
            await self.dev.update()
            self.is_on = bool(self.dev.is_on)
            fx = self.dev.modules.get(Module.LightEffect)
            self.effect_on = bool(fx and fx.effect not in (None, "Off", fx.LIGHT_EFFECTS_OFF if hasattr(fx, "LIGHT_EFFECTS_OFF") else "Off"))
            if self.is_on and not self.effect_on:
                self.brightness = self.dev.modules[Module.Light].brightness or self.brightness
        except Exception as e:
            self._drop(e)

    async def welcome(self):
        """Walking in / "I'm back": checks the strip first. Already on: leave it. Off (or music mode): soft fade up in
        his default colour. Returns "already", "on", or False if the strip can't be reached."""
        if not await self.ensure():
            return False
        await self.refresh()
        if self.dev is None:
            return False
        if self.is_on and self.mode != "music":
            return "already"                          # never flash lights that are already on
        self._stop()
        return "on" if await self.on() else False    # soft fade up in his default colour

    # ------------------------------------------------------------ Claude Code signals
    SIGNAL_LOOKS = {
        # name: (hue, saturation, blinks, on seconds, off seconds)
        "permission": (230, 100, 0, 0, 0),       # dark blue, steady: Claude needs you (held until cleared)
        "done": (120, 90, 2, 0.6, 0.3),          # green: finished / stopped
        "waiting": (230, 100, 0, 0, 0),          # dark blue, steady: asking you a question
        "error": (0, 100, 4, 0.25, 0.2),         # red: something went wrong
    }

    held = None                                           # lights as they were before a steady blue hold

    async def clear_hold(self):
        """Ends the steady blue 'Claude needs you' light and puts the lights back."""
        if self.held is None:
            return False
        before, was_effect = self.held
        self.held = None
        if not await self.ensure():
            return False
        await self.restore(before)
        if was_effect and before[0] in MODES:
            await self.mode_named(before[0])
        return True

    async def signal(self, name):
        """Blinks a status colour a few times, then puts the lights back exactly as they were."""
        if name == "clear":
            return await self.clear_hold()
        look = self.SIGNAL_LOOKS.get(name)
        if look is None or not fx_enabled() or not await self.ensure():
            return False
        hue, sat, blinks, on_s, off_s = look
        if blinks == 0:                                   # steady hold: stays on until clear_hold()
            if self.held is None:
                await self.refresh()
                self.held = (self.snapshot(), self.effect_on)
            self._stop()
            await self._send(hue, sat, bri=25, fade=300)
            return True
        await self.clear_hold()
        await self.refresh()
        before = self.snapshot()
        was_effect = self.effect_on
        self._stop()
        for _ in range(blinks):
            await self._send(hue, sat, bri=100, fade=0)
            await asyncio.sleep(on_s)
            await self._send(hue, sat, bri=8, fade=0)
            await asyncio.sleep(off_s)
        await self.restore(before)
        if was_effect and before[0] in MODES:
            await self.mode_named(before[0])
        return True

    # ------------------------------------------------------------ modes
    async def mode_named(self, name):
        if not await self.ensure():
            return False
        self._stop()
        if name in BUILTIN:
            try:
                await self.dev.modules[Module.LightEffect].set_effect(BUILTIN[name])
                self.effect_on = True
            except Exception as e:
                self._drop(e)
                return False
        else:
            self._run(MODES[name](self))
        self.is_on, self.mode = True, name
        return self.dev is not None

    # ------------------------------------------------------------ music mode (fed by jarvis.py's mic)
    async def music_on(self):
        if not await self.ensure():
            return False
        import music
        self._stop()
        await self._effect_off()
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
        if state != self.beat_sent and not self.beat_busy and self.dev is not None:
            self.beat_busy, self.beat_sent = True, state

            async def send():
                try:
                    await self._send(state[0], 95, bri=state[1], fade=0 if beat_seen else 150)
                finally:
                    self.beat_busy = False
            asyncio.create_task(send())


async def mode_chill(fx):
    hues = [220, 245, 260]
    i = 0
    while True:                                   # slow glide between deep blues, the strip does the fading
        await fx._send(hues[i % 3], 70, bri=random.choice([18, 25, 32]), fade=6000)
        i += 1
        await asyncio.sleep(7)


async def mode_night(fx):
    await fx._send(245, 85, bri=4, fade=1500)     # deep indigo night light
    while True:
        await asyncio.sleep(3600)


async def mode_focus(fx):
    await fx._send(temp=6500, bri=100, fade=1000)
    while True:
        await asyncio.sleep(3600)


async def mode_party(fx):
    hues = [185, 280, 320, 220, 150, 300]
    while True:
        await fx._send(random.choice(hues), 95, bri=random.choice([60, 80, 100]), fade=150)
        await asyncio.sleep(random.uniform(0.35, 0.6))


async def mode_movie(fx):
    await fx._send(240, 80, bri=8, fade=1500)
    while True:
        await asyncio.sleep(3600)


MODES = {"chill": mode_chill, "night": mode_night, "focus": mode_focus, "party": mode_party,
         "movie": mode_movie, "study": mode_focus}
MODES.update({name: None for name in BUILTIN})    # built-in effects: started by mode_named, no loop needed
