@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
py -3 -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>nul && set "PY=python"
if defined PY goto suite
echo.
echo  Collimation needs Python, which is not on this PC.
choice /c YN /m " Install it now from the official Windows package source (winget)"
if errorlevel 2 exit /b 1
winget install --id Python.Python.3.13 --exact --scope user
echo.
echo  When it is finished, run this file again.
pause
exit /b
:suite
%PY% -B installation.py --en
if errorlevel 1 pause
