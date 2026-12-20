@echo off
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 goto launcher
python web_app.py --open
goto done
:launcher
py web_app.py --open
:done
if errorlevel 1 pause
