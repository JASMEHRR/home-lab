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
import contextvars
import json
import math
import os
import random
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lights                        # noqa: E402  (also adds the library folder)
import echo                          # noqa: E402
import brain                         # noqa: E402
import commands                      # noqa: E402
import desk
import pc                            # noqa: E402
import eyes                          # noqa: E402
import quips                         # noqa: E402
import teach                         # noqa: E402
import bridge                        # noqa: E402
import phone                         # noqa: E402
import ascend_link                   # noqa: E402
import tunnel                         # noqa: E402
import cleanup                       # noqa: E402
import sounds                        # noqa: E402
import effects                       # noqa: E402
import face                          # noqa: E402
import hands                         # noqa: E402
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
WAKE_CONFIDENCE = 0.80              # how sure the recogniser must be that the word really was "jarvis"
TALK_HUE = 0                         # red, same as walking in
TALK_SECONDS = 4.5
COOLDOWN = 12.0                      # ignore "Jarvis" this long after a reply, so replies never stack up on the Echo
ECHO_DELAY = float(lights.read_env().get("ECHO_DELAY", 0.8))   # Echo starts talking this long after Voice Monkey confirms (tune in .env)
GREETINGS = [                          # only used when the lights really did come on
    "Welcome back, sir. Lights are on.",
    "Good to have you back, sir. All systems are online.",
    "Welcome home, sir. I have taken the liberty of turning on the lights.",
]
GREETINGS_NO_LIGHTS = [                # the strip could not be reached: never claim the lights
    "Welcome back, sir.",
    "Good to have you back, sir.",
    "Welcome home, sir. I can't reach the lights from here.",
]


async def greet(fx, name="sir"):
    """Turns the lights up first, then says only what actually happened."""
    result = await fx.welcome()                          # "on", "already", or False (strip unreachable)
    if result == "already":
        lines = quips.GREETINGS_ALREADY
    else:
        lines = quips.GREETINGS if result else quips.GREETINGS_NO_LIGHTS
    line = random.choice(lines)
    if name != "sir":
        line = line.replace("sir", name)
    return await speak(fx, line, effect=True)


WAKE_PREFIX = {"hey", "ok", "okay", "yo", "hi", "hello", "[unk]"}


def is_wake(result):
    """True only when a confident "jarvis" STARTS the phrase ("Jarvis, ...", "Hey Jarvis ...").
    "Jarvis" in the middle of a sentence (talking about him, dictating) never wakes him."""
    words = result.get("result", [])
    for i, w in enumerate(words[:3]):
        if w.get("word") == "jarvis" and w.get("conf", 0) >= WAKE_CONFIDENCE:
            return all(x.get("word") in WAKE_PREFIX for x in words[:i])
    return False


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


MUSIC = None
SPOKEN = []                            # (time, line) of what Jarvis said recently, to ignore his own voice
OWNER = "JasMehr"                      # the person the room belongs to (his learned face name)
GUARD = {"on": False, "since": 0.0, "visitors": 0, "photos": []}
LEAVE_TIME = 10.0                      # after "watch the room", this long to leave before anything counts
WATCHER = None                         # eyes.EyeToyWatcher, started by listen()
START_MODE = ""
SMALL = os.environ.get("JARVIS_SMALL") == "1"   # no window of his own: the small bar is his face, voice and hands
REPLY = contextvars.ContextVar("reply", default=None)   # lines for the bar, while it waits for an answer
CURRENT_FX = None                      # set by listen(); lets music_running() see the strip's mode


def music_running():
    return CURRENT_FX is not None and CURRENT_FX.mode == "music"


def stop_music():
    global MUSIC
    if music_running():
        MUSIC.terminate()
    MUSIC = None


def _has_leaving(question):
    q = question.lower()
    return any(w in q for w in ("going out", "heading out", "leaving", "going to", "be back", "bye"))


SIGHTINGS = None                       # asyncio queue for watcher events, made by listen()


WATCHERS = {}                          # source -> watcher while CCTV runs ("eyetoy", "laptop")
FEED_ACTIVE = {"source": None, "at": 0.0}
CCTV_NOTE = {"text": ""}


def _primary():
    for src in ("eyetoy", "laptop"):
        w = WATCHERS.get(src)
        if w is not None and w.is_alive() and w.frame is not None:
            return w
    return None


def roommates():
    """Roommates (JARVIS_ROOMMATES in .env, comma separated): when one walks in, CCTV stops and Jarvis welcomes them back."""
    return {n.strip().lower() for n in lights.read_env().get("JARVIS_ROOMMATES", "").split(",") if n.strip()}


async def start_cctv():
    """Switches BOTH cameras on (EyeToy and laptop), each recording its own video. The live panel and the
    stranger photos use whichever camera can see someone. True if at least one camera gives pictures."""
    global WATCHER
    if _primary() is not None:
        return True
    loop_ = asyncio.get_running_loop()
    folder = os.path.join(os.path.dirname(HERE), "captures", "cctv")
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("cctv_%Y%m%d_%H%M%S")
    for source in face.cctv_sources():
        label = "EyeToy" if source == "eyetoy" else "Laptop camera"

        def feed(picture, source=source, label=label):
            w = WATCHERS.get(source)
            sees = bool(w and w.boxes)
            now = time.time()
            # show this camera if it sees someone, or if no camera has seen anyone for 3 s and it's the main one
            if sees or FEED_ACTIVE["source"] in (None, source) or now - FEED_ACTIVE["at"] > 3:
                if sees:
                    FEED_ACTIVE.update(source=source, at=now)
                elif FEED_ACTIVE["source"] not in (None, source) and now - FEED_ACTIVE["at"] <= 3:
                    return
                face.feed(eyes.data_url(picture, 320), f"{label} · CCTV" + (" · sees someone" if sees else ""), rec=True, source=source)

        w = eyes.EyeToyWatcher(lambda kind, name, src=source: loop_.call_soon_threadsafe(SIGHTINGS.put_nowait, (kind, name, src)),
                               feed=feed, record_path=os.path.join(folder, f"{stamp}_{source}"), source=source)
        WATCHERS[source] = w
        w.start()
    for _ in range(70):                       # up to 7 s for the first pictures
        await asyncio.sleep(0.1)
        if all(w.frame is not None or not w.is_alive() for w in WATCHERS.values()):
            break
    for source, w in list(WATCHERS.items()):
        if w.frame is None:
            w.stop()
            WATCHERS.pop(source)
            print(f"  CCTV: {source} gave no picture ({w.status})", flush=True)
            if source == "eyetoy" and "busy" in w.status:
                CCTV_NOTE["text"] = " The EyeToy's busy in another app though, so it's laptop camera only."
        else:
            print(f"  CCTV: {source} recording ({stamp}_{source}_partNN.mp4)", flush=True)
    WATCHER = _primary()
    return WATCHER is not None


def stop_cctv():
    """Both cameras off (EyeToy red light off), recordings finished. Returns a video path or None."""
    global WATCHER
    last = None
    for source, w in list(WATCHERS.items()):
        w.stop()
        w.join(4)
        if w.recorded:
            last = w.recorded[0]
    WATCHERS.clear()
    WATCHER = None
    return last


def end_guard():
    """Stops CCTV mode. Returns a report line if anything happened while he was out."""
    if not GUARD["on"]:
        return ""
    GUARD["on"] = False
    video = stop_cctv()
    if video:
        print(f"  CCTV: video saved to {video}", flush=True)
    n = GUARD["visitors"]
    print(f"  CCTV: stopped, {n} visit(s)", flush=True)
    where = " The recording is in the C C T V folder, under captures."
    if not n:
        return "Nobody came in while you were out, sir." + where
    folder = os.path.join(os.path.dirname(HERE), "captures", "cctv")
    return (f"While you were out, someone I don't recognise came in {'once' if n == 1 else f'{n} times'}. "
            f"I saved the photos and the video, sir. They are in the C C T V folder, under captures.") if folder else ""


async def teach_face(fx, name):
    """Learns a face from the laptop camera, showing what it sees in the pop-up."""
    who = OWNER if name == "me" else teach.clean_name(name)
    if not who:
        return "Who is it, sir? Say: Jarvis, learn this face, his name is Rahul."
    await speak(fx, f"Okay, {('look' if who == OWNER else who + ', look')} at the camera and slowly turn your head. Smile, it's free.",
                effect=False, now=True)
    await asyncio.sleep(3)

    def show(picture):
        face.state("thinking", f"Learning {who}'s face", image=eyes.data_url(picture), caption="Learning")
    n = await asyncio.to_thread(teach.learn_face, who, 20, 20.0, show)
    print(f"  learned {who}: {n} samples", flush=True)
    if not n:
        return f"Couldn't get a clear look at {who}. One face, good light, facing a camera. Please try again."
    return f"Done. I'll know {who} from now on." if who != OWNER else "I know your face now, sir."


async def teach_object(fx, name):
    """Remembers something he shows the laptop camera, with a short description for recognising it later."""
    name = teach.clean_name(name).lower()
    if not name:
        return "What is it called, sir? Say: Jarvis, remember this as my water bottle."
    await speak(fx, f"Hold your {name} up to the laptop camera.", effect=False, now=True)
    await asyncio.sleep(3)
    frame = await asyncio.to_thread(eyes.laptop_picture)
    if frame is None:
        return "The laptop camera gives me no picture, sir."
    face.state("thinking", f"Remembering your {name}", image=eyes.data_url(frame), caption="Laptop camera")
    description = await asyncio.to_thread(brain.describe_object, name, eyes.jpeg(frame, 256))
    teach.remember_object(name, frame, description)
    print(f"  remembered object {name}: {description}", flush=True)
    return f"Saved your {name}. {description[:80]} Noted, chief."


async def run_command(fx, cmd):
    """Does the command for real. Returns the line to say, which only claims what actually worked."""
    global MUSIC
    if cmd.action == "time":
        return cmd.reply
    if cmd.action == "learn_face":
        return await teach_face(fx, cmd.arg)
    if cmd.action == "forget_face":
        name = teach.clean_name(cmd.arg)
        return f"Forgot {name}, sir." if teach.forget_face(name) else f"I don't know a {name}, sir."
    if cmd.action == "list_faces":
        names = teach.known_faces()
        return ("I know " + ", ".join(names) + ". Small circle, respect.") if names else "I don't know anyone yet. Lonely."
    if cmd.action == "learn_object":
        return await teach_object(fx, cmd.arg)
    if cmd.action == "forget_object":
        return f"Forgot the {cmd.arg}, sir." if teach.forget_object(cmd.arg) else f"I don't know a {cmd.arg}, sir."
    if cmd.action == "list_objects":
        things = list(teach.objects())
        return ("I know your " + ", ".join(things) + ".") if things else "You haven't shown me anything yet, sir."
    if cmd.action == "default":
        name, level = cmd.arg
        effects.set_default(name, level)
        ok = await fx.on()
        return quips.line("default", name, cmd.reply) if ok else "Saved, but I can't reach the lights, sir."
    if cmd.action == "guard_on":
        CCTV_NOTE["text"] = ""
        if not await start_cctv():
            return "I can't watch the room, sir. Neither camera is giving me a picture."
        GUARD.update(on=True, since=time.time() + LEAVE_TIME, visitors=0, photos=[])
        print("  CCTV: watching the room", flush=True)
        face.state("idle", "Watching the room")
        if _has_leaving(getattr(cmd, "question", "")):
            await fx.off()
        return cmd.reply + CCTV_NOTE["text"]
    if cmd.action == "guard_off":
        return end_guard() or cmd.reply
    if cmd.action == "look":
        return await look(fx, cmd.arg, getattr(cmd, "question", "") or "What do you see?")
    if cmd.action == "timer":
        return set_timer(fx, cmd.arg, cmd.reply)
    if cmd.action == "song":
        playing = (await asyncio.to_thread(pc.media, "title")).partition(" ")[2]
        return f"{playing}." if playing else "Nothing is playing, sir."
    if cmd.action == "battery":
        return desk.battery()
    if cmd.action in ("refuse", "nothing"):
        return quips.Done(cmd.reply) if cmd.action == "nothing" else cmd.reply
    if cmd.action in ("window", "tab", "switch", "click", "sound", "laptop"):
        failed = await asyncio.to_thread(on_laptop, cmd.action, cmd.arg)
        return failed or quips.Done(cmd.reply)
    if cmd.action in ("media", "volume", "open", "search", "youtube", "youtube_search", "spotify", "close"):
        failed = await do_action(fx, cmd.action, cmd.arg)
        if failed or cmd.extra.get("say"):
            return failed or cmd.reply
        key = cmd.action
        if cmd.action == "media":
            key = {"next": "media_next", "previous": "media_previous", "pause": "media_pause"}.get(cmd.arg, "media_play")
        elif cmd.action == "volume":
            key = f"volume_{cmd.arg}"
        arg = None if cmd.action in ("media", "volume") else cmd.arg
        return quips.line(key, arg, cmd.reply) if cmd.action != "volume" or cmd.arg != "mute" or "unmute" not in cmd.reply.lower() else cmd.reply
    if cmd.action == "music_off":
        ok = await fx.on()
        return quips.line("music_off", None, cmd.reply) if ok else "I can't reach the lights, sir."
    if cmd.action == "music_on":
        # Runs inside Jarvis on his own strip connection and mic: a second program would knock him off the strip.
        ok = await fx.music_on()
        return quips.line("music_on", None, cmd.reply) if ok else "I can't reach the lights, sir."
    ok = False
    if cmd.action == "off":
        ok = await fx.off()
    elif cmd.action == "on":
        ok = await fx.on()
    elif cmd.action == "colour":
        ok = await fx.colour_named(cmd.arg)
    elif cmd.action == "mode":
        ok = await fx.mode_named(cmd.arg)
    elif cmd.action == "brightness":
        ok = await fx.set_brightness(cmd.arg)
    elif cmd.action == "brighter":
        ok = await fx.set_brightness(fx.brightness + cmd.arg)
    elif cmd.action == "dimmer":
        ok = await fx.set_brightness(fx.brightness - cmd.arg)
    if not ok:
        return "I can't reach the lights, sir."
    if cmd.action == "off" and "see you" in cmd.reply.lower():
        return quips.line("leaving", None, cmd.reply)
    arg = cmd.arg if cmd.action in ("colour", "mode", "brightness") else None
    return quips.line(cmd.action, arg, cmd.reply)


def on_laptop(action, arg):
    """Windows, tabs, clicks and sound. "" when it was done, else the line to say."""
    if action == "window":
        return desk.window(arg)
    if action == "tab":
        return desk.tab(arg)
    if action == "switch":
        failed = desk.switch_to(arg)
        return desk.open_it(arg) if failed and desk.knows(arg) else failed
    if action == "click":
        return "" if desk.click(*arg) else "I couldn't find that, sir."
    if action == "sound":
        desk.sound(mute=True) if arg == "mute" else desk.sound(mute=False) if arg == "unmute" else desk.sound(arg, mute=False)
        return ""
    return desk.laptop(arg)


TIMERS = []


def set_timer(fx, wanted, reply):
    """A timer or reminder: (seconds, what about). None cancels them all. They end when Jarvis is closed."""
    if wanted is None:
        running = [t for t in TIMERS if t.when() > asyncio.get_running_loop().time()]
        for t in TIMERS:
            t.cancel()
        TIMERS.clear()
        return quips.Done(reply) if running else "No timer is running, sir."
    seconds, about = wanted
    line = f"You wanted a reminder, sir. {about[0].upper()}{about[1:]}." if about else "Time is up, sir."
    # An empty context: inside a request, speak() only adds its line to the answer that is being written.
    TIMERS.append(asyncio.get_running_loop().call_later(
        seconds, lambda: asyncio.create_task(speak(fx, line)), context=contextvars.Context()))
    return quips.Done(reply)


async def speak(fx, line, effect=True, now=False):
    """Speaks through the small bar if it is open, else the Echo (laptop voice if the Echo can't be reached), and
    breathes the strip while he talks. now: he must hear this before the job goes on ("look at the camera").
    Returns how many seconds from now he will still be talking."""
    t0 = time.time()
    lines = REPLY.get()
    if lines is not None and not now:                    # the bar asked, so the bar shows and speaks it
        SPOKEN.append((time.time(), line))
        del SPOKEN[:-5]
        lines.append(line)
        print(f"Jarvis: {line}  (to the bar)", flush=True)
        face.state("idle", line)
        if effect and fx.strip is not None:
            asyncio.create_task(fx.talk(speech_seconds(line), 0.8))
        return 0.0
    if face.STOP.is_set():                               # he clicked the orb: say nothing
        face.STOP.clear()
        fx._stop()
        print("  stopped from the orb, not speaking", flush=True)
        face.state("idle", "Stopped.")
        return 0.0
    if time.time() < face.SILENT["until"]:              # asked from the phone, "only on my phone"
        face.SILENT["until"] = 0
        face.state("idle", line)
        print(f"  silent (phone only): {line}", flush=True)
        return 0.0
    SPOKEN.append((time.time(), line))
    del SPOKEN[:-5]
    on_bar = await asyncio.to_thread(lambda: hands.up() and hands.say(line))
    on_echo = not on_bar and await asyncio.to_thread(echo.say_now, line)
    where = "bar" if on_bar else "echo sent" if on_echo else "echo failed"
    print(f"Jarvis: {line}  ({where} in {time.time() - t0:.1f} s)", flush=True)
    face.state("speaking", line)
    if not on_echo and not on_bar:
        speak_on_laptop(line)
    seconds = echo.speak_seconds(line) if on_echo else speech_seconds(line)
    wait = ECHO_DELAY if on_echo else 0.3
    if effect and fx.strip is not None:
        asyncio.create_task(fx.talk(seconds, wait))
    asyncio.get_running_loop().call_later(wait + seconds, face.state, "idle")
    return wait + seconds


GREETING_WORDS = {"i'm back", "im back", "i am back", "i'm home", "i am home", "back", "home", ""}
QUESTION_SILENCE = 1.2                 # stop recording the question after this much quiet
START_SILENCE = 4.0                    # wait this long for the first word
BREATH = 0.5                           # after "Jarvis, who invented" wait this much more: he may only be taking a breath
FOLLOW_UP = 5.0                        # seconds after he finishes talking that you can just carry on
QUESTION_MAX = 12.0                     # never record longer than this


TARGET_LEVEL = 3000                    # speech loudness the recognisers like (int16 RMS)
MAX_GAIN = 16.0                        # boost far/quiet speech up to this much (room hiss stays below the wake check)


def gain(pcm, factor=None):
    """Boosts quiet (far away) speech. With no factor, normalises the whole clip to TARGET_LEVEL."""
    import numpy as np
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    if factor is None:
        level = float(np.sqrt(np.mean(a * a))) if len(a) else 0.0
        factor = min(MAX_GAIN, TARGET_LEVEL / max(level, 1.0))
    return np.clip(a * max(1.0, factor), -32768, 32767).astype(np.int16).tobytes()


class AutoGain:
    """Follows how loud speech is reaching the mic and boosts it smoothly for the wake-word engine."""

    def __init__(self):
        self.speech = 600.0

    def __call__(self, chunk, noise):
        level = rms(chunk)
        if level > noise * 2.5:                       # only learn from actual speech, not the room
            self.speech = self.speech * 0.9 + level * 0.1
        return gain(chunk, min(MAX_GAIN, TARGET_LEVEL / max(self.speech, 1.0)))


def clipped(chunk, limit=0.01):
    """True if more than 1% of the samples hit the maximum level, i.e. the mic is distorting."""
    import numpy as np
    a = np.abs(np.frombuffer(chunk, dtype=np.int16).astype(np.int32))
    return len(a) > 0 and (a >= 32000).mean() > limit


def rms(chunk):
    import numpy as np
    a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) if len(a) else 0.0


def called_in_between(rec):
    """Jarvis is talking and somebody says his name: sure enough to go quiet?"""
    if "jarvis" not in json.loads(rec.PartialResult()).get("partial", "").split():
        return False
    words = json.loads(rec.FinalResult()).get("result", [])
    return any(w.get("word") == "jarvis" and w.get("conf", 0) >= WAKE_CONFIDENCE for w in words)


def said_more_after_wake(result):
    """True if the wake-word phrase already had words after "jarvis" (question said in one breath)."""
    words = [w.get("word") for w in result.get("result", [])]
    if "jarvis" not in words:
        return False
    rest = [w for w in words[len(words) - words[::-1].index("jarvis"):] if w != "[unk]"]
    return len(rest) >= 2


MORE_THAN_HIS_NAME = 1.1               # seconds of voice; "Hey Jarvis" alone was at most 0.9 at any loudness


def spoke_on(phrase_audio, noise):
    """True if there was more than his name, even when the wake-word engine knew none of the other words.
    Without this he waits for a question that was already asked."""
    size = RATE // 10 * 2
    levels = [rms(phrase_audio[i:i + size]) for i in range(0, len(phrase_audio) - size + 1, size)]
    voice = max(noise * 3, max(levels, default=0) * 0.12)      # a quiet voice counts as well
    return sum(level >= voice for level in levels) * 0.1 >= MORE_THAN_HIS_NAME


def start_of(phrase_audio, noise, seconds=3.0):
    """The first seconds of speech in a phrase, without the quiet before it. b"" if there was no real speech."""
    size = RATE // 10 * 2
    levels = [rms(phrase_audio[i:i + size]) for i in range(0, len(phrase_audio) - size + 1, size)]
    voice = max(noise * 1.6, max(levels, default=0) * 0.12)
    loud = [i for i, level in enumerate(levels) if level >= voice]
    if len(loud) < 3:                                      # a cough or a key press
        return b""
    first = max(0, loud[0] - 3) * size
    return phrase_audio[first:first + int(seconds * RATE) * 2]


async def called(result, said, noise):
    """Was he called? The wake-word engine is quick but misses his name when it is said fast or softly, so the
    better ear listens to the start of every other phrase as well (about 0.3 s)."""
    if is_wake(result):
        return True
    start = start_of(said, noise)
    if not start or not await asyncio.to_thread(brain.is_calling, gain(start)):
        return False
    print("  his name, heard by the second ear", flush=True)
    return True


MUTED_AFTER = 5.0                      # seconds of perfect silence; a live microphone always has some noise


def quick_command(result):
    """If the wake-word engine already heard a clear, simple command after "Jarvis" (every word confident),
    returns that text so it can run at once. Anything unclear or not a simple command returns ""."""
    words = result.get("result", [])
    names = [w.get("word") for w in words]
    if "jarvis" not in names:
        return ""
    rest = words[names.index("jarvis") + 1:]
    if not rest or any(w.get("word") == "[unk]" or w.get("conf", 0) < 0.9 for w in rest):
        return ""
    text = " ".join(w["word"] for w in rest)
    cmd = commands.parse(text)
    quick_actions = ("welcome", "off", "on", "brighter", "dimmer", "music_on", "music_off", "media", "volume",
                     "time", "guard_on", "guard_off")
    return text if cmd and cmd.action in quick_actions else ""


async def handle(fx, phrase_audio, blocks, noise, one_breath=False, mic=None):
    """Records the rest of the question (unless it was all said in one breath), transcribes it,
    then runs a command or asks the model. Returns seconds the Echo will be busy."""
    t0 = time.time()
    face.state("listening")
    if not one_breath:
        sounds.start()                                   # "I'm listening"
    await asyncio.to_thread(hands.hear, True)            # the orb comes up
    audio, quiet, start, loud = bytearray(phrase_audio), 0.0, time.time(), 0
    while time.time() - start < QUESTION_MAX:
        try:
            item = await asyncio.wait_for(blocks.get(), 1)
        except asyncio.TimeoutError:
            break
        if isinstance(item, tuple):
            if mic is not None and item[0] != mic:
                continue                                   # other mics' audio: not part of this question
            chunk = item[1]
        else:
            chunk = item
        audio += chunk
        show_loudness(chunk, noise)
        quiet = quiet + 0.1 if rms(chunk) < max(400, noise * 3) else 0.0
        loud += quiet == 0.0
        if quiet >= (QUESTION_SILENCE if loud >= 3 else BREATH if one_breath else START_SILENCE):
            break
    sounds.stop()                                        # "got it": not listening any more
    await asyncio.to_thread(hands.hear, False)
    heard = await asyncio.to_thread(brain.transcribe, gain(bytes(audio)))
    print(f"  you said: {heard!r}  ({time.time() - t0:.1f} s)", flush=True)
    if await hand_over(heard):
        return 0.0
    return await answer_question(fx, heard, t0)


LOUD = {"task": None}


def show_loudness(chunk, noise):
    """Lets the light at the edges of the screen follow his voice. Never waits: a late level is left out."""
    if LOUD["task"] is None or LOUD["task"].done():
        LOUD["task"] = asyncio.create_task(asyncio.to_thread(hands.loud, loudness(rms(chunk), noise)))


def loudness(level, noise):
    """0 for the noise of the room, 1 for 30 dB above it."""
    return max(0.0, min(1.0, 20 * math.log10(max(level, 1.0) / max(noise, 1.0)) / 30))


DICTATION_MAX = 120.0                  # seconds
LAST_WORD = 0.5                        # the second tap often comes while the last word is still on its way
DICTATION = {"wanted": None, "end": False}   # wanted: the waiting request, answered by the loop that owns the mics


async def dictate(blocks, noise, mic):
    """Records until he taps again and returns the words as he said them. They are for another program:
    nothing here is run as a command or kept, and the log only tells how many words it were."""
    sounds.start()
    await asyncio.to_thread(hands.hear, True)
    audio, start, loud, end = bytearray(), time.time(), 0, time.time() + DICTATION_MAX
    while time.time() < end:
        if DICTATION["end"]:
            DICTATION["end"], end = False, min(end, time.time() + LAST_WORD)
        try:
            name, chunk = await asyncio.wait_for(blocks.get(), 0.5)
        except asyncio.TimeoutError:
            continue
        if name != mic:
            continue
        audio += chunk
        loud += rms(chunk) >= max(400, noise * 3)
        show_loudness(chunk, noise)
    sounds.stop()
    await asyncio.to_thread(hands.hear, False)
    if loud < 3:                                         # silence: Whisper would make something up
        return ""
    text = await asyncio.to_thread(brain.transcribe, gain(bytes(audio)), True)
    print(f"dictation: {len(text.split())} words from {time.time() - start:.1f} s", flush=True)
    return text


async def hand_over(heard):
    """Gives what he said to the small bar, which runs the conversation. False when the bar is not open."""
    if GUARD["on"] or not await asyncio.to_thread(hands.up):   # guarding: nobody's voice works the screen
        return False
    question = brain.after_wake_word(heard)
    word = question.lower().strip(" .,!?")
    if own_voice(heard) or not word or (rubbish(question) and word not in hands.SHORT):
        print(f"  nothing to hand over ({heard!r})", flush=True)
        face.state("idle")
        await asyncio.to_thread(hands.nothing)
        return True
    BAR["voice"] = await asyncio.to_thread(hands.ask, question)
    return BAR["voice"]


LIGHTS = {"looking": None}             # the search for the light strip that is going on
BAR = {"voice": False,                 # the bar is busy with something he said, not typed
       "talking": False, "cut": False}  # the bar is speaking; he was interrupted


async def reply_to_bar(fx, text, plain):
    """The bar asks: Jarvis's own answer, or "screen" when it is a job for the bar itself."""
    question = brain.after_wake_word(text)
    cmd = commands.parse(question)
    if cmd and cmd.action == "click":                    # by its name first; the slow look at the screen only if that fails
        done = await asyncio.to_thread(desk.click, *cmd.arg)
        print(f"  click {cmd.arg[0]!r}: {done or 'left to the screen part'}", flush=True)
        return {"say": cmd.reply, "quiet": True} if done else {"screen": True}
    if hands.wants(question, cmd, plain, desk.knows):
        print(f"  screen job: {question!r}", flush=True)
        return {"screen": True}
    lines = []
    REPLY.set(lines)                                     # this task only: every line goes back to the bar
    await answer_question(fx, question, typed=True)
    if lines and all(isinstance(line, quips.Done) for line in lines):      # carried out: seen, not talked about
        return {"say": " ".join(lines), "quiet": True}
    return {"say": " ".join(lines) or "I didn't catch that, sir."}


def own_voice(heard, window=40.0):
    """True if what the mic caught is just the Echo repeating what Jarvis said a moment ago."""
    import difflib
    if brain.HIS_NAME.match(heard):                      # he never starts a line with his own name
        return False
    h = " ".join(heard.lower().replace("jarvis", "").split()).strip(" .,!?")
    if len(h) < 4:
        return False
    now = time.time()
    for when, line in SPOKEN:
        if now - when > window:
            continue
        l = " ".join(line.lower().split()).strip(" .,!?")
        # only a near-exact repeat of what he said counts (a short command inside his sentence does not)
        if len(h) >= 0.45 * len(l) and difflib.SequenceMatcher(None, h, l).ratio() > 0.6:
            return True
    return False


# Something the model can answer. "Janus Recroll" is not, and it once explained that as a browser extension.
ASKING = re.compile(
    r"(?i)\?\s*$|^(?:so |and |but |okay |ok |well |hey |please |now |then )*(?:who|what|when|where|why|how|which|whose|is|are|am|was|were"
    r"|do|does|did|can|could|will|would|should|shall|has|have|may|might|isn't|aren't|don't|doesn't"
    r"|tell|explain|give|write|say|define|describe|name|list|translate|spell|calculate|count|convert|compare|suggest"
    r"|recommend|help|summari[sz]e|make|draft|teach|hello|hi|good (?:morning|afternoon|evening))\b"
    r"|\d\s*(?:[-+*/x%]|plus|minus|times|divided|percent)|\bwhat(?:'s| is)\b|\b(?:capital|meaning|definition|population) of\b")


def rubbish(text):
    """Nothing worth sending: no real words (silence, a cough, a single letter)."""
    letters = [c for c in text if c.isalpha()]
    return len(letters) < 3


async def answer_question(fx, heard, t0=None, typed=False):
    """Everything after transcription: greeting, instant commands, then JARVIS (bridge) or the local model."""
    t0 = t0 or time.time()
    if not typed and own_voice(heard):
        print(f"  ignored: that was the Echo repeating Jarvis ({heard!r})", flush=True)
        face.state("idle")
        return 0.0
    question = brain.after_wake_word(heard)
    face.STOP.clear()                                    # a new question: forget any earlier stop click
    face.state("thinking", heard)
    if WATCHER is not None:
        WATCHER.heard_someone()                         # talking to Jarvis means the room is not empty
    if not question.strip(" .,!?"):
        print("  just the wake word, nothing asked", flush=True)
        face.state("idle")
        return 0.0
    if question.lower().strip(" .!?") in GREETING_WORDS:
        return await greet(fx)
    cmd = commands.parse(question)
    if cmd is not None:
        cmd.question = question
    if cmd and cmd.action == "look":
        face.state("thinking", heard)
        return await speak(fx, await look(fx, cmd.arg, question), effect=True)
    if cmd and cmd.action == "welcome":                   # also ends music mode, any other mode, and CCTV
        report = end_guard()
        busy = await greet(fx)
        if report:
            busy += await speak(fx, report, effect=False)
        return busy
    if cmd:
        reply = await run_command(fx, cmd)
        print(f"  command {cmd.action} {cmd.arg or ''} done in {time.time() - t0:.1f} s", flush=True)
        return await speak(fx, reply, effect=False)
    if rubbish(question):
        print("  nothing to send (empty or rubbish transcript)", flush=True)
        face.state("idle")
        return 0.0
    if not ASKING.search(question) and not sounds_like_action(question):
        print("  not a question and nothing he can do, so not answered", flush=True)
        return await speak(fx, "I didn't catch that, sir.")   # the model would make something up about misheard words
    if bridge.connected():                               # JARVIS on the tailnet is the brain when he's online
        session = bridge.new_session()
        t1 = time.time()
        reply = await asyncio.to_thread(bridge.ask, question, session, 8.0)
        print(f"  JARVIS ({session}) {'answered' if reply else 'timed out'} in {time.time() - t1:.1f} s", flush=True)
        if not reply:
            reply = "Sorry, sir, I couldn't reach my systems."
        return await speak(fx, reply, effect=not music_running())
    if fx.strip is None and (LIGHTS["looking"] is None or LIGHTS["looking"].done()):
        LIGHTS["looking"] = asyncio.create_task(fx.ensure(timeout=2))   # meanwhile: an answer never waits for the strip
    before = fx.snapshot()
    if fx.strip is not None and not music_running():
        await fx.thinking()
    t1 = time.time()
    try:
        if sounds_like_action(question):
            action, arg, reply = await asyncio.to_thread(
                brain.route, question, list(effects.COLOURS) + list(effects.WHITES), list(effects.MODES))
        else:                                            # plain chat: the short prompt, much faster
            action, arg, reply = "none", "", await asyncio.to_thread(brain.answer, question)
    except Exception as e:
        print("brain error:", type(e).__name__, str(e)[:100], flush=True)
        action, arg, reply = "none", "", "Sorry, sir, my thinking module is offline."
    fx._stop()
    print(f"  model: {action} {arg!r} in {time.time() - t1:.1f} s", flush=True)
    if action != "none" and not asked_for(action, question):
        print(f"  ignored {action}: not clearly asked for", flush=True)
        action, reply = "none", reply if reply and "mode" not in reply.lower() else "Sorry, sir, say that again?"
    if action != "none":
        result = await do_action(fx, action, arg, question)
        if result:                                   # only report what really happened
            reply = result if (result.startswith("I can't") or action in ("look", "media")) else reply
        elif action in ("search", "youtube"):            # a recorded line: at once, and no names to stumble over
            reply = quips.line(action, None, reply)
        print(f"  did {action} {arg} in {time.time() - t0:.1f} s since you stopped", flush=True)
        return await speak(fx, reply, effect=False)
    print(f"  answer in {time.time() - t1:.1f} s, {time.time() - t0:.1f} s since you stopped", flush=True)
    return await speak(fx, reply, effect=not music_running())


ACTION_HINTS = {
    "lights_off": ("light", "lamp", "dark", "off"), "lights_on": ("light", "lamp", "on"),
    "colour": ("colour", "color", "light", "make it", "turn it") + tuple(effects.COLOURS) + tuple(effects.WHITES),
    "mode": ("mode", "effect", "light", "mood", "vibe", "feel") + tuple(effects.MODES),
    "brightness": ("bright", "dim", "percent", "%"), "brighter": ("bright", "light"), "dimmer": ("dim", "dark", "light"),
    "music_mode_on": ("music mode", "sync", "react to", "dance"), "music_mode_off": ("music mode", "sync", "stop"),
    "media": ("play", "pause", "song", "music", "track", "next", "skip", "previous", "resume", "stop"),
    "volume": ("volume", "loud", "quiet", "mute", "sound", "turn it up", "turn it down"),
    "open": ("open", "launch", "start", "go to"), "search": ("search", "google", "look up", "find"),
    "youtube": ("youtube", "play", "watch"), "look": ("see", "look", "holding", "who is that", "who is this", "who's that", "who's this", "wearing", "this"),
    "time": ("time",),
}


def sounds_like_action(question):
    """Could this be a request to DO something (lights, music, laptop, cameras)? If not, it's just chat."""
    q = question.lower()
    return any(asked_for(a, q) for a in ACTION_HINTS)


def asked_for(action, question):
    """The model may only act when the words point at that kind of action (stops stray actions from chatter)."""
    q = question.lower()
    return any(hinted(h, q) for h in ACTION_HINTS.get(action, ()))


def hinted(hint, q):
    """The hint starts a word, and short ones are the whole word: "on" is not in "telephone"."""
    if not hint.isascii() or not hint[0].isalnum():
        return hint in q
    return re.search(rf"\b{re.escape(hint)}" + (r"\b" if len(hint) <= 4 else ""), q) is not None


ACTION_TO_COMMAND = {"lights_off": "off", "lights_on": "on", "colour": "colour", "mode": "mode",
                     "brightness": "brightness", "brighter": "brighter", "dimmer": "dimmer",
                     "music_mode_on": "music_on", "music_mode_off": "music_off", "time": "time"}


async def look(fx, which, question):
    """Takes pictures and asks the vision model. Uses BOTH cameras: the EyeToy (switched on only for this picture,
    unless CCTV already has it on) and the laptop camera, taken at the same time."""
    face.state("thinking", question)
    want_eyetoy = which in ("room", "both", "close")
    want_laptop = which in ("close", "both", "room")
    tasks = []
    if want_eyetoy:
        if WATCHER is not None and WATCHER.is_alive() and WATCHER.frame is not None:
            async def from_cctv():
                return WATCHER.picture()
            tasks.append(("eyetoy", from_cctv()))
        else:
            tasks.append(("eyetoy", asyncio.to_thread(eyes.eyetoy_picture)))
    if want_laptop:
        tasks.append(("laptop", asyncio.to_thread(eyes.laptop_picture)))
    results = await asyncio.gather(*(t for _, t in tasks), return_exceptions=True)
    pics, used = [], []
    for (tag, _), frame in zip(tasks, results):
        if frame is not None and not isinstance(frame, Exception):
            pics.append(frame); used.append(tag)
    if not pics:
        return "I can't see anything, sir. Neither camera is giving me a picture."
    names = []
    for i, (frame, tag) in enumerate(zip(pics, used)):
        boxed, found = await asyncio.to_thread(eyes.annotate, frame)
        names += found
        eyes.save(boxed, tag)
        face.state("thinking", question, image=eyes.data_url(boxed),
                   caption="EyeToy" if tag == "eyetoy" else "Laptop camera")
    known = sorted({n for n in names if n != "unknown"})
    strangers = max([0] + [names.count("unknown")])
    if "who" in question.lower() and names:
        bits = [("you, sir" if n == OWNER else n) for n in known]
        if strangers:
            bits.append("one person I don't recognise" if strangers == 1 else f"{strangers} people I don't recognise")
        return "I can see " + " and ".join(bits) + "."
    people = ", ".join(known + (["someone not recognised"] if strangers else []))
    t = time.time()
    width = 256 if len(pics) == 1 else 224          # small pictures: 5 s instead of 26 s, same answer
    reply = await asyncio.to_thread(brain.see, question, [eyes.jpeg(p, width) for p in pics], people, OWNER)
    print(f"  looked with {'+'.join(used)} in {time.time() - t:.1f} s (saw: {people or 'no faces'})", flush=True)
    return reply


async def do_action(fx, action, arg, question=""):
    """Runs an action the model picked. Returns "" on success or the line to say if it could not be done."""
    if action == "look":
        return await look(fx, arg if arg in ("room", "close", "both") else "both", question or "What do you see?")
    if action in ACTION_TO_COMMAND:
        name = ACTION_TO_COMMAND[action]
        if name == "colour" and arg not in effects.COLOURS and arg not in effects.WHITES:
            return f"I don't know the colour {arg}, sir."
        if name == "mode" and arg not in effects.MODES:
            return f"I don't have a {arg} mode, sir."
        if name == "brightness":
            digits = "".join(ch for ch in arg if ch.isdigit())
            arg = int(digits) if digits else 70
        if name in ("brighter", "dimmer"):
            arg = 25
        said = await run_command(fx, commands.Command(name, arg or None))
        return said if said.startswith("I can't") else ""
    if action == "media":
        what, _, app = str(arg).partition(" ")
        what = what if what in ("pause", "play", "next", "previous", "stop") else "toggle"
        if not await asyncio.to_thread(pc.media, what):
            if app == "spotify":                             # the app is not on this laptop, only the website
                pc.open_thing("spotify")
                return "I've opened Spotify, sir. Start a song there, then I can pause and skip it."
            return "Nothing is playing, sir."
    elif action == "volume":
        if arg == "mute":
            pc.key("mute")
        else:
            pc.volume("down" if "down" in arg or "low" in arg else "up")
    elif action == "open":
        return await asyncio.to_thread(desk.open_it, arg)
    elif action == "search":
        pc.search(arg)
    elif action == "youtube":
        await asyncio.to_thread(pc.play_on_youtube, arg)
    elif action == "spotify":
        import spotify
        return await asyncio.to_thread(spotify.play, arg)
    elif action == "close":
        return await asyncio.to_thread(desk.close, arg)
    elif action == "youtube_search":
        pc.search_youtube(arg)
    return ""


async def listen():
    SetLogLevel(-1)
    face.start()                         # window first, so the click shows something straight away
    face.state("thinking", "Starting up. Loading my ears and brain, about a minute.")
    print("Loading speech and thinking models...", flush=True)
    print("Ears:", await asyncio.to_thread(brain.load_ears), flush=True)
    await asyncio.to_thread(brain.start_ollama)
    vosk_model = Model(MODEL)

    def new_rec():
        r = KaldiRecognizer(vosk_model, RATE, json.dumps(PHRASES))
        r.SetWords(True)                 # per-word confidence, so loose matches are ignored
        return r
    rec = new_rec()
    try:
        rec.SetEndpointerDelays(5.0, 0.45, 15.0)    # end a phrase after 0.45 s of quiet instead of the default
    except AttributeError:
        pass
    global CURRENT_FX
    fx = CURRENT_FX = effects.Effects()
    await fx.ensure(timeout=4)           # keeps listening even if the strip is not on this Wi-Fi
    if START_MODE == "music":
        await fx.music_on()
    elif START_MODE in effects.MODES:
        await fx.mode_named(START_MODE)
    face.state("idle", "Ready. Say Jarvis.")
    bridge.start()
    phone.start()
    tunnel.start()
    ascend_link.start()
    cleanup.start()

    loop = asyncio.get_running_loop()
    face.ASK["run"] = lambda text, plain: asyncio.run_coroutine_threadsafe(
        reply_to_bar(fx, text, plain), loop).result(60)

    async def injected_questions():
        """Test questions from POST 127.0.0.1:8766/inject (no microphone needed)."""
        nonlocal_busy = 0.0
        while True:
            await asyncio.sleep(0.3)
            for sig in face.take_signals():                  # Claude Code: permission / done / waiting / error
                print(f"  signal from Claude Code: {sig}", flush=True)
                asyncio.create_task(fx.signal(sig))
            for q in bridge.take_injected() + face.take_commands():
                print(f"injected: {q!r}", flush=True)
                await answer_question(fx, "Jarvis, " + q, typed=True)   # buttons/typed: never an echo
    asyncio.create_task(injected_questions())
    global WATCHER
    global SIGHTINGS
    arrivals = SIGHTINGS = asyncio.Queue()    # the EyeToy stays OFF (no red light) until CCTV or a camera question

    async def on_sight():
        """Greets a known person by name when they walk in; fades the lights out when the room empties."""
        while True:
            kind, name, src = await arrivals.get()
            if GUARD["on"] and time.time() < GUARD["since"]:
                continue                                   # still giving him time to leave the room
            if kind == "stranger" and GUARD["on"]:
                seen_by = WATCHERS.get(src) or WATCHER
                if time.time() - GUARD.get("last_stranger", 0) < 30:
                    continue                               # both cameras saw the same person: one warning only
                GUARD["last_stranger"] = time.time()
                pic = seen_by.picture(boxes=True) if seen_by is not None else None
                if pic is not None:
                    path = eyes.save(pic, "cctv")
                    cctv = os.path.join(os.path.dirname(path), "cctv")
                    os.makedirs(cctv, exist_ok=True)
                    moved = os.path.join(cctv, os.path.basename(path))
                    os.replace(path, moved)
                    GUARD["photos"].append(moved)
                    face.state("speaking", "Someone I don't recognise is in the room.",
                               image=eyes.data_url(pic), caption=("EyeToy" if src == "eyetoy" else "Laptop camera") + " · CCTV")
                GUARD["visitors"] += 1
                print("  CCTV: stranger in the room, photo saved", flush=True)
                await speak(fx, random.choice([f"Hello. {OWNER} is not here right now. He'll be back in a bit. And yes, I'm recording.",
                                              f"Hey there. {OWNER} is out right now, back in a bit. Don't touch anything, I'm watching."]), effect=False)
                continue
            if kind == "arrived" and GUARD["on"]:
                if name == OWNER:
                    print(f"  CCTV: {OWNER} is back", flush=True)
                    report = end_guard()
                    await greet(fx, name)
                    if report:
                        await asyncio.sleep(4)
                        await speak(fx, report, effect=False)
                elif name.lower() in roommates():          # a roommate is home: CCTV off, say hi
                    print(f"  CCTV: {name} (roommate) is home, stopping CCTV", flush=True)
                    end_guard()
                    face.state("idle", f"Welcome back, {name}. CCTV off.")
                    await speak(fx, f"Welcome back, {name}.", effect=False)
                else:
                    GUARD["visitors"] += 1
                    print(f"  CCTV: {name} came in", flush=True)
                    await speak(fx, f"Hey {name}. {OWNER}'s out right now, back in a bit. Make yourself at home.", effect=False)
                continue
            if kind == "arrived":
                print(f"  eyes: {name} walked in", flush=True)
                if fx.mode in ("off", "on") or not fx.is_on:
                    await greet(fx, name)
                else:                                   # a mode is running: keep it, just say hello
                    await speak(fx, random.choice([f"Welcome back, {name}.", f"Good to see you, {name}."]), effect=False)
            elif kind == "empty" and fx.is_on and fx.mode != "music" and not GUARD["on"]:
                print("  eyes: room empty, lights off", flush=True)
                await fx.off()
    asyncio.create_task(on_sight())
    if not SMALL:
        await asyncio.to_thread(echo.warm_up)

    async def keep_warm():
        while True:
            await asyncio.sleep(45)
            await asyncio.to_thread(echo.warm_up)
    if not SMALL:
        asyncio.create_task(keep_warm())
    blocks = asyncio.Queue()

    # Every mic Jarvis can hear through gets its OWN wake-word listener (laptop, EyeToy, jack), so each hears
    # whole words. Whichever catches "Jarvis" records the question, from that same mic.
    def make_cb(name):
        def cb(data, frames, t, status):
            loop.call_soon_threadsafe(blocks.put_nowait, (name, bytes(data)))
        return cb

    print('Listening. Say "Jarvis" and a question. Ctrl+C to stop.', flush=True)

    async def stop_when_window_closes():
        """Jarvis only runs while his face window is open: closing it switches him off."""
        while True:
            await asyncio.sleep(0.5)
            if face.window_closed():
                print("Face window closed (or never opened): Jarvis switching off.", flush=True)
                if WATCHERS:
                    await asyncio.to_thread(stop_cctv)     # finish the video files and turn the cameras off
                os._exit(0)

    async def stop_when_bar_closes():
        """The same rule without a window: when the small bar is closed, Jarvis switches off."""
        gone, limit = time.time(), 120.0                   # the bar may still be loading
        while True:
            await asyncio.sleep(2)
            if await asyncio.to_thread(hands.status) is not None:
                gone, limit = time.time(), 15.0
            elif time.time() - gone > limit and not face.viewers():
                print("The bar is closed: Jarvis switching off.", flush=True)
                if WATCHERS:
                    await asyncio.to_thread(stop_cctv)
                os._exit(0)
    asyncio.create_task(stop_when_bar_closes() if SMALL else stop_when_window_closes())
    import contextlib
    with contextlib.ExitStack() as mics:
        names = []
        for name, dev in lights.all_mics():
            try:
                mics.enter_context(sd.RawInputStream(device=dev, samplerate=RATE, blocksize=1600,
                                                     dtype="int16", channels=1, callback=make_cb(name)))
                names.append(name)
            except Exception as e:
                print(f"Mics: {name} not usable: {e}", flush=True)
        print("Mics: " + " + ".join(names) + " (each listens for 'Jarvis' on its own)", flush=True)
        mic_off = {n.strip() for n in lights.read_env().get("JARVIS_MICS_OFF", "").split(",") if n.strip()}
        mic_level = {n: 0.0 for n in names}

        def list_mics():
            return [{"name": n, "on": n not in mic_off, "level": round(min(1.0, mic_level[n] / 6000.0), 3)} for n in names]

        def set_mic(name, on):
            if name not in names:
                return
            (mic_off.discard if on else mic_off.add)(name)
            lights.save_env_value("JARVIS_MICS_OFF", ",".join(sorted(mic_off)))
            print(f"Mics: {name} switched {'on' if on else 'off'} from settings", flush=True)
        face.MICS.update(list=list_mics, set=set_mic)

        async def want_dictation():
            if not face.EARS["on"] or all(n in mic_off for n in names):
                return {"error": "My microphone is switched off, sir."}
            if DICTATION["wanted"] is not None:
                return {"error": "I'm already writing, sir."}
            DICTATION.update(wanted=loop.create_future(), end=False)
            return await DICTATION["wanted"]
        face.DICTATE.update(run=lambda: asyncio.run_coroutine_threadsafe(want_dictation(), loop).result(170),
                            end=lambda: DICTATION.update(end=True))
        state = {n: {"rec": rec if n == names[0] else new_rec(), "agc": AutoGain(), "noise": 300.0,
                     "phrase": bytearray()} for n in names}
        busy_until, follow_until = 0.0, 0.0

        def fresh_ears():
            while not blocks.empty():
                blocks.get_nowait()
            for other in state.values():                   # every ear starts fresh after a reply
                other["rec"].Reset()
                other["phrase"] = bytearray()

        async def follow_the_bar():
            """After the bar has answered something he said, listen on for a moment without the wake word."""
            nonlocal busy_until, follow_until
            talking = False
            while True:
                await asyncio.sleep(0.3 if talking or BAR["voice"] else 1.0)
                s = await asyncio.to_thread(hands.status) or {}
                BAR["talking"] = bool(s.get("speaking"))
                if BAR["cut"]:                             # interrupted: the ears are open already
                    BAR["cut"] = talking = BAR["talking"]
                elif s.get("speaking"):
                    talking = True
                    busy_until = time.time() + 1.5         # his own voice is in the room
                elif talking:
                    talking = False
                    fresh_ears()
                    busy_until = time.time() + 0.4
                    if BAR["voice"]:
                        BAR["voice"] = bool(s.get("busy"))
                        follow_until = busy_until + FOLLOW_UP
                        await asyncio.to_thread(hands.more, FOLLOW_UP)
        asyncio.create_task(follow_the_bar())
        sounds.ready()                                   # start-up chime: he's loaded and listening
        while True:
            mic, data = await blocks.get()
            st = state[mic]
            level = rms(data)
            if level > 2:
                st["silent"] = 0.0
            else:
                st["silent"] = st.get("silent", 0.0) + 0.1
                if abs(st["silent"] - MUTED_AFTER) < 0.05 and mic not in mic_off and face.EARS["on"]:
                    print(f"Mics: {mic} is muted in Windows, only silence comes in", flush=True)
                    await asyncio.to_thread(hands.cannot_hear)
            mic_level[mic] = max(level, mic_level[mic] * 0.8)    # live level for the settings panel
            if mic in mic_off or not face.EARS["on"]:
                continue                                   # switched off in settings, or muted on the bar
            if face.LISTEN.is_set():                       # the mic button on the bar
                face.LISTEN.clear()
                print("mic button: listening", flush=True)
                fresh_ears()
                await handle(fx, b"", blocks, st["noise"], mic=mic)
                fresh_ears()
                continue
            if DICTATION["wanted"] is not None:            # double-tap right Ctrl
                fresh_ears()
                wanted, words = DICTATION["wanted"], ""
                try:
                    words = await dictate(blocks, st["noise"], mic)
                finally:
                    DICTATION["wanted"] = None
                    if not wanted.done():
                        wanted.set_result({"text": words})
                fresh_ears()
                continue
            if level < st["noise"] * 2:
                st["noise"] = st["noise"] * 0.98 + level * 0.02  # slowly tracks that mic's background noise
            noise = st["noise"]
            if fx.mode == "music" and mic == names[0]:
                import numpy as np
                fx.music_feed(time.time(), np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768)
            st["phrase"] += data
            st["phrase"] = st["phrase"][-RATE * 2 * 10:]   # keep the last 10 s of the current phrase
            if clipped(data):                              # distorting block: don't feed garbage to the ear
                continue
            if not st["rec"].AcceptWaveform(st["agc"](data, noise)):
                if BAR["talking"] and not BAR["cut"] and called_in_between(st["rec"]):
                    print("called while talking: quiet, and listening", flush=True)
                    BAR.update(cut=True, talking=False, voice=False)
                    await asyncio.to_thread(hands.ask, "stop")
                    fresh_ears()
                    busy_until, follow_until = 0.0, time.time() + FOLLOW_UP
                    await asyncio.to_thread(hands.more, FOLLOW_UP)
                continue                           # wait for a finished phrase: partials have no confidence
            result = json.loads(st["rec"].Result())
            text = result.get("text", "")
            said, st["phrase"] = bytes(st["phrase"]), bytearray()
            if text and text != "[unk]":
                print("  hearing:", text, flush=True)
            follow_up = (text and text != "[unk]" and busy_until < time.time() < follow_until
                         and len([w for w in result.get("result", []) if w.get("conf", 0) > 0.6]) >= 2)
            back_home = GUARD["on"] and any(p in f" {text} " for p in (" i'm back ", " i am back ", " im back ", " i'm home "))
            if back_home and not is_wake(result):
                print("  CCTV: heard 'I'm back' (no wake word needed while watching)", flush=True)
                said = said                                    # the phrase itself is the request
            if is_wake(result) and time.time() < busy_until and "stop" in text.split():
                print("heard:", text, "(while talking)", flush=True)
                await asyncio.to_thread(hands.ask, "stop")
                continue
            free = time.time() > busy_until and not BAR["talking"]
            wake = is_wake(result) or (free and not follow_up and not back_home and await called(result, said, noise))
            if (wake or follow_up or back_home) and time.time() > busy_until:
                if follow_up and not wake:
                    print("  follow-up (no wake word needed)", flush=True)
                    follow_until = 0.0                             # window used: no closing chime
                print("heard:", text, f"(mic: {mic})", flush=True)
                quick = quick_command(result) or (hands.up() and hands.short_answer(result))
                if quick:                                  # clear simple command: act now, skip the slow transcription
                    print(f"  quick: {quick!r} (no second transcription)", flush=True)
                    busy = 0.0 if await hand_over("Jarvis, " + quick) else await answer_question(fx, "Jarvis, " + quick)
                else:
                    busy = await handle(fx, said, blocks, noise,
                                        said_more_after_wake(result) or spoke_on(said, noise), mic)
                busy_until = time.time() + busy + 2.5          # ignore the Echo's own voice (its delay varies)
                follow_until = busy_until + FOLLOW_UP              # then listen for a follow-up without "Jarvis"
                if busy > 0:
                    window_id = follow_until

                    def open_window():
                        face.state("listening")
                        sounds.start()

                    def close_window(wid=window_id):
                        if follow_until == wid:                   # not taken by a follow-up
                            face.state("idle")
                            sounds.stop()
                    asyncio.get_running_loop().call_later(max(0.0, busy_until - time.time()), open_window)
                    asyncio.get_running_loop().call_later(max(0.0, follow_until - time.time()), close_window)
                else:                                      # the bar has it: follow_the_bar opens the window
                    busy_until = follow_until = 0.0
                fresh_ears()


async def test():
    fx = effects.Effects()
    await fx.ensure()
    await asyncio.sleep(await greet(fx) + 1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--test", action="store_true")
    p.add_argument("--mode", default="", help="light mode to start in, e.g. music or ocean")
    p.add_argument("--record", action="store_true", help="record the greetings in Ascend's voice")
    a = p.parse_args()
    START_MODE = a.mode
    if a.record:
        record_clips()
        sys.exit()
    try:
        asyncio.run(test() if a.test else listen())
    except KeyboardInterrupt:
        pass
