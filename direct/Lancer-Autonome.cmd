@echo off
setlocal
cd /d "%~dp0"
set "PY=python"
if exist "env\Scripts\python.exe" set "PY=env\Scripts\python.exe"
%PY% -B demarrer.py --verifier >nul 2>nul && goto ready
python -c "import sys,tkinter;assert sys.version_info[:2]>=(3,11) and sys.maxsize>2**32" >nul 2>nul
if errorlevel 1 (py -3 -m venv env || goto err) else (python -m venv env || goto err)
set "PY=env\Scripts\python.exe"
%PY% -m pip install --only-binary=:all: -r requirements.txt || goto err
%PY% -B demarrer.py --verifier || goto err
:ready
if /I "%~1"=="--verifier" exit /b 0
if /I "%~1"=="--installer" (
    %PY% -B raccourci.py || goto err
    exit /b 0
)
%PY% -B demarrer.py %* || goto err
exit /b 0
:err
echo Verifier Python 3.11+ x64 avec Tk, et Internet pour installer les dependances.
pause
exit /b 1
