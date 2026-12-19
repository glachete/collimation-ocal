@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
py -3 -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>nul && set "PY=python"
if not defined PY echo Run "Install Collimation (English)" before this tool.
if defined PY %PY% -B diagnostic.py --en
pause
