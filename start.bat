@echo off
REM One-click launcher for ArchMentor (Windows). Opens backend and frontend in two windows.
setlocal
set ROOT=%~dp0

if not exist "%ROOT%backend\.venv\Scripts\python.exe" (
  echo [setup] Creating Python virtual environment...
  python -m venv "%ROOT%backend\.venv" || goto :error
  "%ROOT%backend\.venv\Scripts\python.exe" -m pip install -r "%ROOT%backend\requirements.txt" || goto :error
)
if not exist "%ROOT%frontend\node_modules" (
  echo [setup] Installing frontend packages...
  pushd "%ROOT%frontend" && call npm install && popd || goto :error
)

start "ArchMentor backend :8000" cmd /k "cd /d "%ROOT%backend" && .venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000"
start "ArchMentor frontend :3000" cmd /k "cd /d "%ROOT%frontend" && npm run dev"

echo.
echo Backend:  http://localhost:8000/docs
echo Frontend: http://localhost:3000   (opens in a few seconds)
timeout /t 8 >nul
start "" http://localhost:3000
exit /b 0

:error
echo Setup failed - see the messages above.
pause
exit /b 1
