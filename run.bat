@echo off
REM ===== Global Visa Autopilot - start the dashboard (opens http://127.0.0.1:8765) =====
setlocal
cd /d "%~dp0"
title Global Visa Autopilot

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Visa Autopilot is not installed yet.
  echo  Run the install command from README.md once, then start it again.
  echo.
  pause
  exit /b 1
)

REM Make Tesseract OCR available for reading passport images (default install folder)
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" set "PATH=%PATH%;C:\Program Files\Tesseract-OCR"

REM If the dashboard is already running, just open it in the browser
powershell -NoProfile -Command "try { $null = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8765/; exit 0 } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:8765/"
  exit /b 0
)

echo.
echo  Starting Global Visa Autopilot...  Dashboard: http://127.0.0.1:8765
echo  Keep this window open while you work. Close it to stop the app.
echo.
".venv\Scripts\python.exe" -m dashboard.app
if errorlevel 1 (
  echo.
  echo  The app stopped with an error. See data\logs\dashboard.log for details.
  pause
)
