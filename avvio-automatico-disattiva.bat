@echo off
rem Toglie l'avvio automatico dello scanner.
powershell -NoProfile -Command "Remove-Item -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Startup')+'\Scanner OKX.lnk')"
echo Avvio automatico disattivato.
pause
