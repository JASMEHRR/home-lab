"""
Light signals for Claude Code (called by hooks in ~/.claude/settings.json):

    python claude_light.py permission | done | waiting | error

steady dark blue = Claude needs you (stays until cleared from the phone page or Ascend), green = finished or stopped, red = error.
If Jarvis is running it does the blinking (on his own strip connection); otherwise this talks to the strip itself.
The same signal is not repeated within 15 s, so a burst of failing tools gives one blink, not twenty.
Never blocks Claude Code: any problem is silently ignored.
"""
import json
import os
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LIBS = r"C:\Users\jasme\posture-pylibs"
VALID = {"permission", "done", "waiting", "error", "clear"}
QUIET = 15.0


def too_soon(name):
    stamp = os.path.join(tempfile.gettempdir(), f"claude_light_{name}.txt")
    try:
        if time.time() - os.path.getmtime(stamp) < QUIET:
            return True
    except OSError:
        pass
    with open(stamp, "w") as f:
        f.write(str(time.time()))
    return False


def via_jarvis(name):
    req = urllib.request.Request("http://127.0.0.1:8770/signal", json.dumps({"signal": name}).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=1.5) as r:
            return r.status in (200, 204)
    except Exception:
        return False


def direct(name):
    import asyncio
    sys.path.insert(0, LIBS)
    sys.path.insert(0, HERE)
    import effects
    if not effects.fx_enabled():
        return

    async def go():
        fx = effects.Effects()
        if await fx.ensure(timeout=6):
            await fx.signal(name)
            try:
                await fx.dev.disconnect()
            except Exception:
                pass
    asyncio.run(go())


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in VALID or too_soon(name):
        return
    if not via_jarvis(name):
        direct(name)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
