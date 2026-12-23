@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto :install
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython
%PY% -m venv .venv || goto :err
:install
.venv\Scripts\python -m pip install -q -r requirements.txt || goto :err
rem Desktop window (optional: opens in the browser if this fails)
.venv\Scripts\python -m pip install -q pywebview
.venv\Scripts\python app.py || goto :err
exit /b
:nopython
echo Python was not found. Install it from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" during setup, then run this file again.
pause
exit /b
:err
echo Something went wrong. Please copy the messages above and send them.
pause
