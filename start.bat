@echo off
cd /d "%~dp0"
if not exist venv (
    python -m venv venv
    call venv\Scripts\activate.bat
    python -m pip install -i https://pypi.org/simple -r requirements.txt
) else (
    call venv\Scripts\activate.bat
)
python app.py
if errorlevel 1 pause
