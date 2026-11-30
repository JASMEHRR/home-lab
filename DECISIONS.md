# Decisions made without asking

- 2026-11-20: Read "turn on plugins" as Stremio add-ons. Only official/legal ones; piracy add-ons (Torrentio etc.) are out. Undo: add others yourself in Stremio > Add-ons.
- 2026-11-20: Installer saved in apks\stremio-windows\ so it can be re-run or checked later. Undo: delete the folder.
- 2026-11-20: Installed per-user (/CURRENTUSER) so no admin prompt was needed while you were away. Undo: uninstall from Settings > Apps.
- 2026-11-20: Picked the x64 installer (laptop is AMD64). Kept the installer and its SHA-256 in BUILD_STATE.md.

- 2026-12-01 Jarvis: light commands go through a fixed word router (commands.py), not the model, so they run in under 0.2 s and Jarvis never claims an action that did not happen. Undo: delete the commands.parse branch in jarvis.handle.
- 2026-12-01 Jarvis colours: cyan (hue 185) is Jarvis's own colour, violet while thinking; red removed everywhere incl. camera walk-in and palm. Undo: lights.SCENES / effects.JARVIS.
- 2026-12-01 Talking effect: smooth sine breathe (cyan, 35-100%, 1.4 s period) instead of random flicker, then the strip returns to the previous mode.
- 2026-12-01 Far field: software auto gain (up to 8x) before the wake word and before transcription; wake confidence 0.85 -> 0.80. Undo: MAX_GAIN / WAKE_CONFIDENCE in jarvis.py.
- 2026-12-01 Echo: retries up to 4 times at once because college Wi-Fi cuts about half of new connections to Voice Monkey instantly.
- 2026-12-01 Speed: kept whisper "base" (0.8 s) over "tiny" (0.4 s) because far-away speech needs the accuracy. Undo: brain.WHISPER = "tiny".
- 2026-12-01 Speed: when the question is said in the same breath as "Jarvis", no second silence wait (saves ~0.6-1 s).
- 2026-12-01 Model: qwen3.5:4b is ~13 tokens/s whatever the context size (3.7 GB, half on CPU on the 4 GB GTX 1650); a 2B model would be faster but needs a download. Not done.
- 2026-12-01 Lights now go through python-kasa (one connection): the strip's own built-in effects (Ocean, Aurora, Rainbow, Sunrise, Sunset, Raindrop, Lightning, Spring, Icicle) and its own smooth fades. "oceanic" = Ocean. Two connections at once knocked each other off, so music mode runs inside Jarvis too. Undo: git revert the effects.py rewrite.
- 2026-12-01 "I'm back ..." at the start of a sentence is always the greeting (ends any mode); "going to another room", "heading out", "good night", "bye" turn the lights off. "music mode" is ignored when only talked about ("why is it still on music mode").
- 2026-12-01 Tapo's own "react to music" listens through the phone's mic in the Tapo app; the strip has no mic and can't be told to do it from the laptop. Jarvis's music mode is the laptop-mic version.
