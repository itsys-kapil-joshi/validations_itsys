@echo off
REM ============================================================
REM  RMS Validator & Product Mapping - One click launcher
REM  Pehli baar: environment banata hai + dependencies install
REM  Uske baad: seedha app chala deta hai
REM ============================================================

cd /d "%~dp0"

REM --- Python installed hai ya nahi check karo ---
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python install nahi mila. Pehle Python 3.8+ install karein: https://www.python.org/downloads/
    echo [ERROR] Install karte waqt "Add Python to PATH" tick zaroor karein.
    pause
    exit /b 1
)

REM --- venv nahi hai to banao aur dependencies install karo ---
if not exist "venv\Scripts\activate.bat" (
    echo ============================================================
    echo  Pehli baar setup ho raha hai... thoda wait karein.
    echo ============================================================
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] Virtual environment banane me problem aayi.
        pause
        exit /b 1
    )
    call "venv\Scripts\activate.bat"
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependencies install nahi ho payi. Internet connection check karein.
        pause
        exit /b 1
    )
) else (
    call "venv\Scripts\activate.bat"
)

REM Naye packages (jaise selenium) auto install — sirf missing wale
pip install -r requirements.txt -q

echo ============================================================
echo  App start ho raha hai... Browser me khul jayega.
echo  Band karne ke liye is window me Ctrl + C dabayein.
echo ============================================================
streamlit run app.py

pause
