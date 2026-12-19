@echo off
cd /d "%~dp0"
start "" pythonw.exe -B "%~dp0demo_ocal.py"
if errorlevel 1 pause
