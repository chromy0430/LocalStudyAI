@echo off
setlocal
set PYTHONUTF8=1
set LOCALSTUDY_ROOT=E:\LocalStudyAI
"E:\LocalStudyAI\.venv\Scripts\python.exe" "E:\LocalStudyAI\tools\unity_codemode\unity_agent_runner.py" %*
endlocal
