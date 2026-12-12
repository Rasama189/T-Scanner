' Avvia lo scanner senza finestra (resta acceso in background, si riavvia da solo se va in errore).
' Per aprire la dashboard: http://localhost:8000  -  per spegnerlo: ferma.bat o il pulsante nelle impostazioni.
Set sh = CreateObject("WScript.Shell")
dir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
sh.Run "cmd /c """ & dir & "\avvio.bat"" --silenzioso", 0, False
' Con l'opzione /senzabrowser (la usa l'avvio automatico con Windows) la dashboard non si apre.
If Not WScript.Arguments.Named.Exists("senzabrowser") Then
  WScript.Sleep 4000
  sh.Run "http://localhost:8000"
End If
