@echo off
rem Run any project command: run.bat <command> [args]
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo run setup.bat first
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m host %*
exit /b %ERRORLEVEL%
