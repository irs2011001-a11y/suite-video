# Genera suite-video.ico (PNG 256px dentro de un .ico) con System.Drawing. Sin dependencias.
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot "suite-video.ico"
$n = 256
$bmp = New-Object System.Drawing.Bitmap $n, $n
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = 'AntiAlias'
$g.Clear([System.Drawing.Color]::Transparent)

function RoundRect($x, $y, $w, $h, $r) {
  $p = New-Object System.Drawing.Drawing2D.GraphicsPath
  $p.AddArc($x, $y, $r, $r, 180, 90); $p.AddArc($x + $w - $r, $y, $r, $r, 270, 90)
  $p.AddArc($x + $w - $r, $y + $h - $r, $r, $r, 0, 90); $p.AddArc($x, $y + $h - $r, $r, $r, 90, 90)
  $p.CloseFigure(); return $p
}

$bg = RoundRect 8 8 240 240 56
$grad = New-Object System.Drawing.Drawing2D.LinearGradientBrush ([System.Drawing.Point]::new(0,0)), ([System.Drawing.Point]::new(256,256)), ([System.Drawing.Color]::FromArgb(255,255,183,3)), ([System.Drawing.Color]::FromArgb(255,251,86,7))
$g.FillPath($grad, $bg)

$white = [System.Drawing.Brushes]::White
$tri = @([System.Drawing.Point]::new(98,58), [System.Drawing.Point]::new(98,152), [System.Drawing.Point]::new(176,105))
$g.FillPolygon($white, $tri)
$g.FillPath($white, (RoundRect 52 178 152 16 16))
$g.FillPath($white, (RoundRect 82 205 92 16 16))

$ms = New-Object System.IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$png = $ms.ToArray()
$fs = [System.IO.File]::Create($out)
$bw = New-Object System.IO.BinaryWriter $fs
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]1)
$bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0)
$bw.Write([uint16]1); $bw.Write([uint16]32); $bw.Write([uint32]$png.Length); $bw.Write([uint32]22)
$bw.Write($png); $bw.Close(); $fs.Close()
$g.Dispose(); $bmp.Dispose()
Write-Output "Icono creado: $out"
