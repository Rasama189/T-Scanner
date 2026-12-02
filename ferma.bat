@echo off
rem Spegne lo scanner in modo pulito (salva il conto paper prima di chiudere).
powershell -NoProfile -Command "try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/shutdown -TimeoutSec 5 | Out-Null; Write-Host 'Scanner spento.' } catch { Write-Host 'Lo scanner non era acceso.' }"
timeout /t 2 >nul
