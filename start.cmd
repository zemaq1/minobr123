@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
if not exist ".venv\ready" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  echo ok > .venv\ready
)
".venv\Scripts\python.exe" setup_model.py
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -B app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check Python 3.12 x64 and your internet connection, then retry.
pause
exit /b 1
