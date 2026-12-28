@echo off
setlocal
cd /d "%~dp0"

if not exist .env (
    copy .env.example .env >nul
    echo Created .env. Add your GROQ_API_KEY to it, then run start.bat again.
    start notepad .env
    pause
    exit /b 1
)

if not exist venv\Scripts\python.exe (
    echo Creating the Python environment...
    python -m venv venv || goto :failed
)

echo Installing Python packages...
venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :failed

echo Building the website...
pushd frontend
call npm install --no-fund --no-audit --loglevel=error || (popd & goto :failed)
call npm run build || (popd & goto :failed)
popd

echo.
echo Analyst AI is starting at http://127.0.0.1:8000
echo Keep this window open. Press Ctrl+C to stop.
echo.
start "" /b cmd /c "timeout /t 6 /nobreak >nul & start http://127.0.0.1:8000"
venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo Something went wrong. Read the message above.
pause
exit /b 1
