@echo off
rem One-time setup (safe to re-run): creates .venv, installs dependencies, creates .env.
setlocal
cd /d "%~dp0"

rem ---- find Python 3.11 or newer ----
set "PYTHON="
where py >nul 2>nul && (
  py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PYTHON=py -3"
)
if not defined PYTHON (
  where python >nul 2>nul && (
    python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PYTHON=python"
  )
)
if not defined PYTHON (
  echo error: Python 3.11 or newer is required.
  echo   install: winget install Python.Python.3.12
  echo   then open a new terminal and run setup.bat again.
  exit /b 1
)
echo Using %PYTHON%

rem ---- virtualenv + dependencies ----
if not exist ".venv\Scripts\python.exe" (
  %PYTHON% -m venv .venv
  if errorlevel 1 (
    echo error: could not create .venv
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m host setup
if errorlevel 1 exit /b 1

echo.
echo System tools to install yourself (skip what you already have):
echo   mosquitto   winget install EclipseFoundation.Mosquitto
echo   Wireshark   winget install WiresharkFoundation.Wireshark   (tick Npcap)
echo   typst       winget install Typst.Typst
echo   USB driver  install the CP210x or CH340 driver if the ESP32 shows no COM port
echo.
echo Next: run.bat doctor
