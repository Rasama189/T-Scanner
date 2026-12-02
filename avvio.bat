@echo off
rem Scanner OKX EMA9/VWAP - avvio con doppio clic (Windows)
rem Se il programma si chiude per un errore, questo lanciatore lo riavvia da solo dopo 5 secondi.
cd /d "%~dp0"
title Scanner OKX EMA9/VWAP

if not exist ".venv\Scripts\python.exe" (
  echo Prima installazione: creo l'ambiente Python...
  python -m venv .venv || (echo Python 3.11 o superiore non trovato. Installalo da python.org e riprova. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Installazione delle dipendenze fallita. & pause & exit /b 1)
)

if not exist "frontend\dist\index.html" (
  echo Preparo la dashboard, serve Node.js...
  pushd frontend
  call npm install && call npm run build
  popd
)

set "OPEN="
if /i "%~1"=="--silenzioso" set "OPEN=--no-browser"

echo.
echo  Scanner acceso: dashboard su http://localhost:8000
echo  Per spegnerlo: pulsante "Spegni il programma" nelle impostazioni, oppure ferma.bat
echo.

:ciclo
".venv\Scripts\python.exe" -m backend.main %OPEN%
if %errorlevel%==0 goto fine
echo.
echo  Il programma si e' chiuso per un errore (codice %errorlevel%). Riavvio tra 5 secondi...
echo  Dettagli in data\logs\scanner.log
timeout /t 5 /nobreak >nul
set "OPEN=--no-browser"
goto ciclo

:fine
echo  Programma spento.
if /i not "%~1"=="--silenzioso" timeout /t 3 >nul
