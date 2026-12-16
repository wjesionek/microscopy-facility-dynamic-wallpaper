' Starts wallpaper_client.ps1 without flashing a console window.
' The script's exit code is passed on, so the scheduled task's
' "Last Run Result" stays meaningful.
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
rc = sh.Run("powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\wallpaper_client.ps1""", 0, True)
WScript.Quit rc
