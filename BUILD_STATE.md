# Build state: Jarvis upgrade (overnight, started 2026-12-01)

(Previous build here, Stremio on the laptop, finished; see git history.)

## Goal
Jarvis on the laptop does things, not just talks, hears from across the room, answers faster,
drives the L900 strip with smooth cool-coloured modes, and shows a live orb face like Ascend / Glass Home.
Finish line:
- "Jarvis, lights off / on / ocean mode / brighter / blue" changes the strip and Jarvis says so (truthfully).
- Wake word works from ~2 to 3 m at normal voice (software gain).
- Light commands answered with no model call; questions answered with one short sentence.
- No red anywhere in Jarvis's effects; talking effect is a smooth breathe, not a flicker.
- `Jarvis.bat` opens the orb face full screen and it changes state live (idle / listening / thinking / speaking).

## Stages
1. done: actions. Fast command router (lights on/off, modes, brightness, colours, music mode, time) + model fallback
   that can return an action. Jarvis only claims what actually ran.
2. done: light engine. Cool palette, smooth breathe for talking/thinking, new modes (ocean, aurora, focus, chill,
   night, party), no red.
3. done, unverified by voice at distance: far field. Automatic gain on mic audio before wake word and transcription; tuned confidence.
4. done: latency. Command path skips the model; measure and trim each step; keep models warm.
5. done: face. smartcam/face/ page with Glass Home's orb.js, live state over a local event stream, full screen.
6. done: Jarvis.bat launcher, README row, Jarvis running.

## Now
Finished. Waiting on voice tests in the room (far-field distance, end-to-end timing).

## Blocked
- Strip control only works on college Wi-Fi (strip lives there). On other networks the light commands run but can't
  reach the strip, and Jarvis says so.

## How to run and test
- `py -m pytest -q smartcam` (PYTHONPATH=C:\Users\jasme\posture-pylibs)
- Run: `Smart Camera.bat` (camera) / `PYTHONPATH=C:\Users\jasme\posture-pylibs py smartcam\jarvis.py` (Jarvis)
- Needs Ollama (qwen3.5:4b) and the Voice Monkey token in smartcam/.env.

## Bridge to JARVIS (spec from JARVIS, 2026-12-01)
- done: bridge.py (tailnet-only :8765, /health, /next long-poll, /reply, X-Bridge-Key, BRIDGE_KEY in .env), wired into jarvis.py,
  8 s fallback line, late replies 410, session ids s-yyyymmdd-n, rubbish filter, start-jarvis.bat, logs in smartcam/logs.
- tested locally on 127.0.0.1 (BRIDGE_HOST override): health ok, 401 without key, Wi-Fi address refused, inject -> /next 1.1 s,
  /reply -> Echo spoke once, unknown/used id -> 410.
- blocked: Tailscale on this laptop is stuck "NoState" on college Wi-Fi (coordination server unreachable). Needs another network
  (phone hotspot). Then: start Jarvis (bridge binds 100.x), run `py smartcam\send_bridge_key.py` (key to fedora, local copy deleted).
- deviation: Whisper small.en on GPU not possible yet: cuBLAS borrowed from Ollama, but cuDNN is missing and the small.en download
  is blocked on college Wi-Fi. Using base on CPU (~0.8 s).

## One Jarvis (2026-12-23)
- The login entry `localdive` starts the orb, which stays hidden until "Jarvis" is heard and starts `jarvis_launch.pyw --small`. Start menu "Jarvis" opens his own window as before.
- `smartcam/hands.py`: link to the orb (ask, say, hear, status, with the token from its instance.json) and `wants()`, the rule for what is a screen job.
- `POST 127.0.0.1:8770/ask` {text, plain} -> {"say": ...} or {"screen": true}; also `/listen`, `/ears`, `/ping`.
- The orb's code: D:\Apps\localdive\src (branch batcomp-fixes, never pushed). George's lines: D:\Apps\localdive\record_lines.py after a change in quips.py.
- What is on the screen: localdive `overlay/stage.py` (face, his words, the answer) and `overlay/glow.py` (edge light, drawn on the Intel chip). `hands.hear/loud/more/nothing` drive it from here. Dictation: `/dictate` in face.py, `dictate()` in jarvis.py.
