@echo off
setlocal
cd /d "%~dp0"

python -m venv .venv
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo Virtual environment ready.
echo Activate it with: .venv\Scripts\activate
echo Start the app with: streamlit run app_portafoglio.py
