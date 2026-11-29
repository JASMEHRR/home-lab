@echo off
cd /d "%~dp0"
set PYTHONPATH=C:\Users\jasme\posture-pylibs
py smartcam\app.py %*
if errorlevel 1 pause
