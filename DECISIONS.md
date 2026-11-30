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
