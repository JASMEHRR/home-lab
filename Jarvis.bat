@echo off
rem Starts Jarvis (wake word, local brain, Echo voice, light control) and opens his face full screen.
rem Close the black "Jarvis" window to stop him. Press F11 or Alt+F4 on the face to leave full screen / close it.
cd /d "%~dp0"
set PYTHONPATH=C:\Users\jasme\posture-pylibs
start "Jarvis" /min py -u smartcam\jarvis.py
rem the face page waits for Jarvis to come up, so open it straight away
timeout /t 4 /nobreak >nul
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app=http://127.0.0.1:8770 --start-fullscreen --new-window
