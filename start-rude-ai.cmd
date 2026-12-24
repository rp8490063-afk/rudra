@echo off
setlocal
set "ROOT=%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python and try again.
  pause
  exit /b 1
)

if exist "%ProgramFiles%\nodejs\npm.cmd" set "PATH=%ProgramFiles%\nodejs;%PATH%"
where npm.cmd >nul 2>nul
if errorlevel 1 (
  echo npm was not found. Install Node.js and try again.
  pause
  exit /b 1
)

if not exist "%ROOT%.env" (
  copy "%ROOT%.env.example" "%ROOT%.env" >nul
  echo Created .env from the example. Add your private Gemini key and owner password hash there.
)

py -c "import fastapi, uvicorn, google.genai, multipart, dotenv" >nul 2>nul
if errorlevel 1 (
  echo Installing backend requirements...
  py -m pip install -r "%ROOT%backend\requirements.txt"
  if errorlevel 1 (
    echo Backend dependency installation failed.
    pause
    exit /b 1
  )
)

if not exist "%ROOT%frontend\node_modules" (
  echo Installing frontend requirements...
  pushd "%ROOT%frontend"
  call npm.cmd install
  if errorlevel 1 (
    popd
    echo Frontend dependency installation failed.
    pause
    exit /b 1
  )
  popd
)

curl.exe --fail --silent --max-time 2 http://127.0.0.1:8000/api/health >nul 2>nul
if errorlevel 1 (
  start "RUDE AI Backend" powershell.exe -NoExit -Command "Set-Location -LiteralPath '%ROOT%backend'; py -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
)

curl.exe --fail --silent --max-time 2 http://127.0.0.1:5173/ >nul 2>nul
if errorlevel 1 (
  start "RUDE AI Frontend" powershell.exe -NoExit -Command "Set-Location -LiteralPath '%ROOT%frontend'; npm.cmd run dev -- --host 127.0.0.1 --strictPort"
)

set /a ATTEMPTS=0
:wait_for_frontend
curl.exe --fail --silent --max-time 2 http://127.0.0.1:5173/ >nul 2>nul
if not errorlevel 1 goto open_app
set /a ATTEMPTS+=1
if %ATTEMPTS% geq 15 goto open_app
timeout /t 1 /nobreak >nul
goto wait_for_frontend

:open_app
start "" "http://127.0.0.1:5173/"
echo RUDE AI opened in your browser.
echo Real AI replies need GEMINI_API_KEY in the private .env file.
echo Owner controls need a private ADMIN_PASSWORD_HASH in .env.
echo Restart the backend window after changing .env values.
exit /b 0
