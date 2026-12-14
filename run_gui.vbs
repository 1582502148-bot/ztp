' Run ZTP GUI hidden, no black console window
' If DHCP needs UDP 67 admin right, right-click this file -> Run as administrator

On Error Resume Next

Dim fso, log, sh, base
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

base = fso.GetParentFolderName(WScript.ScriptFullName)
Set log = fso.OpenTextFile(base & "\_vbs_debug.log", 2, True)
log.WriteLine Now & " [run_gui.vbs] started, launching run_gui.bat (hidden)"

sh.Run "cmd.exe /c """ & base & "\run_gui.bat""", 0, False

If Err.Number <> 0 Then
    log.WriteLine "  Run error: " & Err.Number & " " & Err.Description
    MsgBox "Start ZTP GUI failed: " & Err.Description & vbCrLf & vbCrLf & "Check run_gui.bat and python install.", 16, "ZTP Start Error"
Else
    log.WriteLine "  Run called OK"
End If
log.Close
