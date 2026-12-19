@echo off
rem Launch AERO-TWIN AI on Windows.
rem Creates the virtual environment and installs dependencies on first run.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Creating the virtual environment and installing dependencies...
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" "main.py"
