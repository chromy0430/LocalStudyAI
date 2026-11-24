@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Run setup first. See README.md.
  pause
  exit /b 1
)
echo Exam Studio: http://127.0.0.1:8520
".venv\Scripts\python.exe" run.py
pause
