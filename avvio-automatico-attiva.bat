@echo off
rem Avvia lo scanner (senza finestra) a ogni accesso a Windows, con un collegamento nella cartella Esecuzione automatica.
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Scanner OKX.lnk'); $s.TargetPath='wscript.exe'; $s.Arguments='\"%~dp0avvio-silenzioso.vbs\" /senzabrowser'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo Avvio automatico attivato: lo scanner partira' a ogni accesso a Windows.
pause
