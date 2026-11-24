@echo off
setlocal
chcp 65001 >nul
title LocalStudyAI Studio
echo [LocalStudyAI Studio] Starting Studio...
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0.." || goto :location_error
if not exist ".venv\Scripts\python.exe" goto :location_error
if not exist "LocalStudyAI_Studio\studio_web.py" goto :location_error
".venv\Scripts\python.exe" -u "LocalStudyAI_Studio\studio_web.py" --open-browser
set "studio_exit=%errorlevel%"
if "%studio_exit%"=="0" exit /b 0
echo.
echo [ERROR] Studio stopped with exit code %studio_exit%. See the message above.
pause
exit /b %studio_exit%

:location_error
echo [ERROR] Cannot find the project Python or Studio launcher.
echo Expected folder: %~dp0..\LocalStudyAI_Studio
pause
exit /b 1
