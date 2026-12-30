@echo off
setlocal
cd /d "%~dp0"

title Campus Wall - Launcher

echo ============================================
echo   Campus Wall  (Python Web Server)
echo ============================================
echo.

rem ---- Pick a Python that already has flask+bcrypt ----
rem   1) .venv\Scripts\python.exe   project virtual env (prepared)
rem   2) python on PATH
rem   3) TRAE bundled interpreter

set "PY="

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import flask, bcrypt" >nul 2>nul
  if not errorlevel 1 set "PY=.venv\Scripts\python.exe"
)

if not defined PY (
  python -c "import flask, bcrypt" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)

set "TRAE=%APPDATA%\TRAE SOLO CN\ModularData\ai-agent\vm\tools\python\python.exe"
if not defined PY (
  if exist "%TRAE%" (
    "%TRAE%" -c "import flask, bcrypt" >nul 2>nul
    if not errorlevel 1 set "PY=%TRAE%"
  )
)

rem ---- Still nothing: build .venv and install deps ----
if not defined PY (
  echo [INFO] Building project virtual env .venv and installing dependencies...
  python -m pip install --disable-pip-version-check virtualenv >nul 2>nul
  python -m virtualenv ".venv" >nul 2>nul
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
  if errorlevel 1 (
    echo [ERROR] Dependency install failed. Run manually:
    echo         python -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
  )
  set "PY=.venv\Scripts\python.exe"
)

if not defined PY (
  echo [ERROR] No usable Python found. Install Python 3.10+ from:
  echo         https://www.python.org/downloads/
  echo.
  pause
  exit /b 1
)

echo [INFO] Using Python: %PY%
echo [INFO] Starting web server at http://localhost:3000/ (Ctrl+C to stop)
echo ============================================
echo.

rem ---- 本地开发默认配置（生产由 /etc/campus-wall/campus-wall.env 提供）----
if not defined ADMIN_PASSWORD set "ADMIN_PASSWORD=admin123"
if not defined SESSION_SECRET set "SESSION_SECRET=dev-only-session-secret"

"%PY%" server.py

echo.
echo Server stopped.
pause
