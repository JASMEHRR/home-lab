@echo off
rem Starts Jarvis: wake word + transcription + lights + Echo voice + the bridge to JARVIS on the tailnet,
rem and opens his face. Closing the face window switches Jarvis off.
rem Logs: smartcam\logs\jarvis.log (everything, bridge lines start with "Bridge:" / "JARVIS")
cd /d "%~dp0\.."
start "" "C:\Users\jasme\AppData\Local\Programs\Python\Python312\pythonw.exe" "%~dp0jarvis_launch.pyw"
