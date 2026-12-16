' Starts wallpaper_refresh.ps1 without flashing a console window in the
' user's session. Passes the exit code on (task "Last Run Result").
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
rc = sh.Run("powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\wallpaper_refresh.ps1""", 0, True)
WScript.Quit rc
