"""
Tapo L900 light strip control, run on a background thread so the camera never waits for Wi-Fi.

Login comes from smartcam/.env:
  TAPO_EMAIL=you@example.com
  TAPO_PASSWORD=your-tapo-password
  TAPO_IP=192.168.x.x        (optional: found automatically and saved to .env if missing)

Run `py smartcam/lights.py` to find the strip and flash it once as a test.
"""
import asyncio
import os
import queue
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LIBS = r"C:\Users\jasme\posture-pylibs"
if os.path.isdir(LIBS) and LIBS not in sys.path:
    sys.path.insert(0, LIBS)

# tapo is imported only inside connect(): Windows Smart App Control can block its DLL, and Jarvis
# (python-kasa) must still start when that happens.

ENV_PATH = os.path.join(HERE, ".env")

# name: (hue 0-360, saturation 0-100, brightness 1-100); None = turn off
SCENES = {
    "welcome": ("fade", 185, 100),   # Jarvis cyan, using the strip's own off/on animation, when I walk in
    "breathe": ("breathe", 185, 100),  # cyan, fades up and down twice then stays on
    "on": (185, 90, 100),         # open palm: on, Jarvis cyan
    "focus": "white",             # bright cool white (no gesture yet)
    "warm": "warm",               # thumbs up: cosy warm white
    "party": (280, 100, 100),     # peace sign: purple
    "chill": (210, 90, 40),       # pointing up: dim blue
    "dim": "dim",                 # thumbs down: very low warm
    "off": None,                  # fist
}


def laptop_mic():
    """Index of the laptop's built-in mic (never the EyeToy's), or None for the Windows default."""
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if (d["max_input_channels"] > 0 and "Realtek" in d["name"] and "Array" in d["name"]
                and sd.query_hostapis(d["hostapi"])["name"] == "MME"):   # MME: opens at 16 kHz mono reliably
            return i
    return None


def jack_mic():
    """Index of a mic plugged into the laptop's jack ("Microphone (Realtek(R) Audio)"), or None."""
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if (d["max_input_channels"] > 0 and "Realtek" in d["name"] and "Array" not in d["name"]
                and sd.query_hostapis(d["hostapi"])["name"] == "MME"):
            return i
    return None


def eyetoy_mic():
    """Index of the EyeToy's own microphone (MME), or None."""
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and "EyeToy" in d["name"] and sd.query_hostapis(d["hostapi"])["name"] == "MME":
            return i
    return None


def all_mics():
    """Every real microphone Windows offers (MME, 16 kHz mono friendly), as [(short name, index)].
    Skips virtual ones (Sound Mapper, Steam). Names change when things are plugged in, so nothing is hard-coded."""
    import sounddevice as sd
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] < 1 or sd.query_hostapis(d["hostapi"])["name"] != "MME":
            continue
        name = d["name"]
        if "Sound Mapper" in name or "Steam" in name:
            continue
        short = "EyeToy mic" if "EyeToy" in name else ("external mic" if "EXTERNAL" in name.upper() else name)
        out.append((f"{short} #{i}" if any(short == n for n, _ in out) else short, i))
    return out


def read_env():
    env = {}
    if os.path.isfile(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"')
    return env


def save_env_value(key, value):
    lines = []
    if os.path.isfile(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if not l.startswith(key + "=")]
    lines.append(f"{key}={value}")
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def ensure_env_template():
    if not os.path.isfile(ENV_PATH):
        with open(ENV_PATH, "w", encoding="utf-8") as f:
            f.write("# Fill these two lines with your Tapo app login. This file never leaves the laptop.\n"
                    "TAPO_EMAIL=\nTAPO_PASSWORD=\n")


async def find_strip(client):
    async for found in await client.discover_devices("255.255.255.255", 5):
        try:
            dev = found.get()
        except Exception:
            continue
        if dev.model.upper().startswith("L9"):
            return dev.address[0] if isinstance(dev.address, tuple) else str(dev.address)
    return None


async def connect():
    env = read_env()
    email, password = env.get("TAPO_EMAIL"), env.get("TAPO_PASSWORD")
    if not email or not password:
        ensure_env_template()
        raise RuntimeError(f"Fill TAPO_EMAIL and TAPO_PASSWORD in {ENV_PATH}")
    from tapo import ApiClient
    client = ApiClient(email, password)
    ip = env.get("TAPO_IP")
    if ip:
        try:
            return await client.l900(ip)
        except Exception:
            pass                               # IP changed; look again
    ip = await find_strip(client)
    if not ip:
        raise RuntimeError("Could not find the L900 strip on this Wi-Fi. Is it on and on the same network?")
    save_env_value("TAPO_IP", ip)
    return await client.l900(ip)


BREATHE_LEVELS = [5, 25, 50, 75, 100, 75, 50, 25]   # one breath, about 2.5 s
BREATHS = 2


async def breathe(strip, hue, sat, stop=lambda: False):
    await strip.set().on().brightness(5).hue_saturation(hue, sat).send(strip)
    for level in BREATHE_LEVELS[1:] + BREATHE_LEVELS * (BREATHS - 1) + [100]:
        if stop():                      # a newer scene was asked for: let it take over
            return
        await strip.set_brightness(level)
        await asyncio.sleep(0.25)


async def apply(strip, scene, stop=lambda: False):
    spec = SCENES[scene]
    if spec is None:
        await strip.off()
        return
    if spec == "white":
        await strip.set().on().brightness(100).color_temperature(5500).send(strip)
    elif spec == "warm":
        await strip.set().on().brightness(70).color_temperature(2700).send(strip)
    elif spec == "dim":
        await strip.set().on().brightness(5).color_temperature(2500).send(strip)
    elif spec[0] == "fade":
        info = await strip.get_device_info()
        if info.device_on:
            await strip.off()           # the strip plays its own fade-out
            await asyncio.sleep(1.5)
        await strip.set().on().brightness(spec[2]).hue_saturation(spec[1], 100).send(strip)
    elif spec[0] == "breathe":
        await breathe(strip, spec[1], spec[2], stop)
    else:
        hue, sat, bri = spec
        await strip.set().on().brightness(bri).hue_saturation(hue, sat).send(strip)


class Lights(threading.Thread):
    """Call .show("welcome") from any thread. Only the newest request is sent."""

    def __init__(self):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.status = "connecting to lights"
        self.current = None

    def show(self, scene):
        if scene != self.current or scene == "welcome":
            self.current = scene
            self.q.put(scene)

    def run(self):
        asyncio.run(self._main())

    async def _main(self):
        strip = None
        while True:
            scene = await asyncio.to_thread(self.q.get)
            while not self.q.empty():
                scene = self.q.get_nowait()
            for attempt in range(2):
                try:
                    if strip is None:
                        strip = await connect()
                    await apply(strip, scene, lambda: not self.q.empty())
                    self.status = f"lights: {scene}"
                    break
                except Exception as e:
                    strip = None
                    self.status = f"lights error: {e}"[:80]
                    print(time.strftime("%H:%M:%S"), self.status, flush=True)


if __name__ == "__main__":
    async def test():
        strip = await connect()
        print("Found strip at", read_env().get("TAPO_IP"))
        for s in sys.argv[1:] or ("welcome", "party", "focus"):
            print("scene", s)
            await apply(strip, s)
            await asyncio.sleep(1.5)
    asyncio.run(test())
