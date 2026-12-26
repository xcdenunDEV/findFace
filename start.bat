@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [FindFace] Membuat virtual environment Python...
    python -m venv venv
    echo [FindFace] Menginstall dependensi...
    venv\Scripts\python.exe -m pip install --upgrade pip
    venv\Scripts\python.exe -m pip install -r requirements.txt
)

set FINDFACE_SUPERVISED=1
set EXTRA_ARGS=

:run_server
echo [FindFace] Menjalankan server lokal di http://127.0.0.1:8000 ...
venv\Scripts\python.exe run.py %EXTRA_ARGS%
if %ERRORLEVEL% EQU 42 (
    echo [FindFace] Memulai ulang server...
    set EXTRA_ARGS=--no-browser
    timeout /t 1 /nobreak >nul
    goto run_server
)
pause
