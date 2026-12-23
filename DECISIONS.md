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

- 2026-12-23 One Jarvis: the small orb (localdive, D:\Apps\localdive) is now his face, voice and hands; this program runs hidden behind it (`--small`) for the wake word, lights, cameras and chat. The Start menu entry still opens his own window, unchanged (JasMehr asked to keep it). The orb is invisible until "Jarvis" is heard (`hidden` in [jarvis]). Undo: take [jarvis] out of localdive's config.toml.
- 2026-12-23 Brain in the small version: qwen3.5:2b, shared with the bar. Measured: chat 1.3-2.6 s against 4-6 s for the 4B, home choices 3 s against 11 s (but 2 of 6 right against 4 of 6), and swapping two brains costs 8-9 s each time. The phrases it got wrong are now instant rules. Undo: JARVIS_LLM in jarvis_launch.pyw.
- 2026-12-23 Voice: the free "George" voice (Kokoro) was liked but starts after 2.5-4.7 s. Fixed lines are recorded by George once and play at once; new sentences use a quick copy of him (Pocket TTS). Undo: take [tts] out of localdive's config.toml.
- 2026-12-23 Alexa is no longer used while the small orb is open (Voice Monkey's free monthly amount is also used up until 28 Dec).
- 2026-12-23 Security: only this laptop and Jarvis's own page may talk to port 8770 (Host and Origin check); websites could send orders and read the phone link before. The phone page and CCTV mode can never start screen jobs.
- 2026-12-23 The mic button on the orb means "listen now"; mute is in the menu of the icon next to the clock.
- 2026-12-23 Saying "Jarvis" while he talks makes him go quiet and listen. After a question said in one breath he waits 0.5 s more, because a short pause cut questions in half. Undo: BREATH in jarvis.py.
- 2026-12-23 The external mic was switched off in his settings (JARVIS_MICS_OFF), so he heard nothing at all; switched on for the wake word JasMehr asked for.
- 2026-12-23 No bar any more when he is called (JasMehr asked): only his face, the words he heard and the answer, top centre, plus the edge light of Jarvis desktop (same colours, made smoother; amber while he works the screen). While the edges glow he is listening or working, also in the 5 s after an answer. The bar opens only for typing. Clicks go through all of it, and screenshots do not show it, so his own eyes never see it. Undo: `hidden = false` in [jarvis].
- 2026-12-23 Taken over from Jarvis desktop: double-tap right Shift = type to him, double-tap right Ctrl = dictate into the program in front (again = stop and write). It never presses Enter, and the log keeps only the number of words. Both use the same keys as Jarvis desktop: do not run the two at the same time. Undo: `text_box_tap` and `dictate_tap` in [hotkeys].
- 2026-12-23 Parakeet (already on D with localdive) writes down what he says instead of Whisper Base: as accurate as Whisper small.en in my ten test sentences, 0.5 s instead of 1.1 s. It also listens for his name when the wake-word engine is not sure: 106 of 112 test calls heard instead of 92, false calls unchanged (1 of 48). Computer voices, not JasMehr's. Undo: `JARVIS_WHISPER=base` in .env.
- 2026-12-23 "Open YouTube and play X" and "play X" start the first YouTube video directly. Before, the first went to the mouse, which clicked around in whatever window was in front, and the second only opened the list of results.
- 2026-12-23 When only silence comes in for 5 s, he says once on the screen that the microphone is muted in Windows. He never unmutes it himself.
- 2026-12-23 A sentence that begins with "Jarvis" is never taken for his own echo. Before, "Jarvis, search for X on YouTube" was thrown away in silence when his last line had been "Searching for X on Google".
- 2026-12-23 Lines for search and YouTube no longer repeat the searched words. They are recorded by George, so they play at once; new sentences take about as long to make as to say, which is what made him stumble. After changing quips.py run `D:\Apps\localdive\venv\Scripts\python.exe D:\Apps\localdive\record_lines.py`. Long new sentences are made in parts: he starts after about 2 s instead of 4.
- 2026-12-23 "Search for X on YouTube" opens the list of results, "play X" starts the first video.
- 2026-12-23 No jokes, slang or puns any more, in fixed lines and in chat (JasMehr dislikes them). This also counts for his original window, which reads the same lines. Undo: quips.py and SYSTEM/ROUTER in brain.py from commit 7d774a3.
- 2026-12-23 Only George's own recordings are heard. Sentences nobody recorded (chat answers, the time) are shown, not spoken, because JasMehr finds the quick copy bad. Undo: `copy = true` in [tts].
- 2026-12-23 Pause, play, next and previous go through Windows' own list of players (media.ps1) instead of a blind key press, so "pause" never starts anything and he says so when nothing is playing. The Spotify app is not on this laptop: he can open the website and then pause or skip, but not start a song there.

## 23 Dec 2026, evening: just do it, and say little
- What was carried out is shown in the caption and not spoken. Only answers and problems are spoken. Undo: return plain text instead of `quips.Done`.
- Pages open in Chrome, because he asks for Chrome and Windows' default is Edge. Undo: `browser=""` in `pc.go`.
- A song on Spotify starts through the page's own play button (Windows accessibility, no mouse). He has to be signed in there.
- `desk.py`: programs, windows, tabs, clicks by name, exact volume, timers, battery. Buttons that can't be taken back (send, delete, buy) stay with the screen part, which asks first.
- Shutting down and restarting by voice is refused: too easy to mishear.
- A sentence that is neither a question nor something he can do gets "I didn't catch that", never the model. It explained the misheard "Recroll" as a browser extension.
- Timers end when Jarvis is closed.
- `conftest.py` blocks every real action in tests, after a test opened pages in his Chrome.
