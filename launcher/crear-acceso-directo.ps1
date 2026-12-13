# Crea el acceso directo "Suite Video" en el escritorio (abre la app en su propia ventana).
$root = Split-Path $PSScriptRoot -Parent
$ico = Join-Path $PSScriptRoot "suite-video-claqueta.ico"
if (-not (Test-Path $ico)) { & (Join-Path $PSScriptRoot "make-icon.ps1") }
$desktop = [Environment]::GetFolderPath("Desktop")
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop "Suite Video.lnk"))
$s.TargetPath = "$env:WINDIR\System32\wscript.exe"
$s.Arguments = '"' + (Join-Path $PSScriptRoot "suite-video.vbs") + '"'
$s.WorkingDirectory = $root
$s.IconLocation = "$ico,0"
$s.Description = "Suite Video - herramientas de video locales"
$s.Save()
Write-Output "Acceso directo creado en $desktop"
