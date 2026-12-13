' Lanzador de Suite Video: arranca el servidor local (oculto) si hace falta y abre la ventana de la app.
Option Explicit
Dim sh, fso, root, url, Q, py, cmd, edge, i
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
url = "http://127.0.0.1:8765"
Q = Chr(34)

Function Alive()
  Dim h
  On Error Resume Next
  Set h = CreateObject("MSXML2.ServerXMLHTTP.6.0")
  h.setTimeouts 500, 500, 500, 500
  h.open "GET", url & "/api/_ping", False
  h.send
  Alive = (Err.Number = 0 And h.status = 200)
  On Error GoTo 0
End Function

If Not Alive() Then
  py = root & "\.venv\Scripts\python.exe"
  If Not fso.FileExists(py) Then
    MsgBox "No se encontró el entorno de Python (.venv). Ejecuta run.bat una vez para crearlo.", 48, "Suite Video"
    WScript.Quit 1
  End If
  If Not fso.FolderExists(root & "\data") Then fso.CreateFolder root & "\data"
  sh.CurrentDirectory = root
  cmd = "cmd /c " & Q & Q & py & Q & " -m uvicorn core.server:app --host 127.0.0.1 --port 8765 >> " & Q & "data\server.log" & Q & " 2>&1" & Q
  sh.Run cmd, 0, False
  For i = 1 To 120
    WScript.Sleep 500
    If Alive() Then Exit For
  Next
End If

edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
If Not fso.FileExists(edge) Then edge = "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
If fso.FileExists(edge) Then
  sh.Run Q & edge & Q & " --app=" & url & " --user-data-dir=" & Q & root & "\data\edge-profile" & Q & " --no-first-run --window-size=1280,860", 1, False
Else
  sh.Run url
End If
