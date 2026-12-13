@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 exit /b 1
if not exist ".venv\Scripts\pythonw.exe" (
    echo Python environment not found. See README.md.
    pause
    popd
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 desktop_app.py
popd
