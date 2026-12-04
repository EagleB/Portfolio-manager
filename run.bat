@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Creating it...
    python -m venv .venv
    if errorlevel 1 (
        echo Python could not create the virtual environment.
        exit /b 1
    )

    call ".venv\Scripts\activate.bat"
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Dependencies could not be installed.
        exit /b 1
    )
)

".venv\Scripts\python.exe" -m streamlit run app_portafoglio.py
