@echo off
cd /d "%~dp0"
set "PY=python"
if exist env\Scripts\python.exe set "PY=env\Scripts\python.exe"
%PY% -B diagnostic.py --en
pause
