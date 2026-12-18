@echo off
rem Launch AERO-TWIN AI (desktop dashboard).
rem Uses pythonw.exe so no console window stays open.
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" "main.py"
