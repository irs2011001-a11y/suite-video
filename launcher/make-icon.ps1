# Genera suite-video-claqueta.ico (PNG 256px dentro de un .ico) con System.Drawing. Sin dependencias.
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot "suite-video-claqueta.ico"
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
$g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255,30,33,43))), $bg)
$amber = [System.Drawing.Color]::FromArgb(255,255,183,3)
$g.DrawPath((New-Object System.Drawing.Pen $amber, 6), $bg)

# Claqueta: cuerpo + brazo superior con franjas diagonales
function Stripes($g, $x, $y, $w, $h) {
  $path = New-Object System.Drawing.Drawing2D.GraphicsPath
  $path.AddRectangle([System.Drawing.RectangleF]::new($x, $y, $w, $h))
  $st = $g.Save()
  $g.SetClip($path)
  $g.FillRectangle([System.Drawing.Brushes]::White, $x, $y, $w, $h)
  $k = $x - $h
  while ($k -lt $x + $w) {
    $poly = @([System.Drawing.PointF]::new($k, $y + $h), [System.Drawing.PointF]::new($k + $h, $y),
              [System.Drawing.PointF]::new($k + $h + 22, $y), [System.Drawing.PointF]::new($k + 22, $y + $h))
    $g.FillPolygon([System.Drawing.Brushes]::Black, $poly)
    $k += 44
  }
  $g.Restore($st)
  $g.DrawRectangle((New-Object System.Drawing.Pen ([System.Drawing.Color]::Black), 3), $x, $y, $w, $h)
}

$g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255,43,47,60))), (RoundRect 44 118 168 112 14))
$g.DrawPath((New-Object System.Drawing.Pen ([System.Drawing.Color]::White), 4), (RoundRect 44 118 168 112 14))
Stripes $g 44 118 168 30                   # franja fija
$armBmp = New-Object System.Drawing.Bitmap 172, 34
$ag = [System.Drawing.Graphics]::FromImage($armBmp); $ag.SmoothingMode = 'AntiAlias'
Stripes $ag 2 2 168 30                     # brazo (bitmap aparte, luego se rota)
$ag.Dispose()
$g.TranslateTransform(44, 118); $g.RotateTransform(-16)
$g.DrawImage($armBmp, -2, -36)             # brazo abierto (bisagra izquierda)
$g.ResetTransform()
$g.FillEllipse((New-Object System.Drawing.SolidBrush $amber), 36, 108, 18, 18)  # bisagra
$ab = New-Object System.Drawing.SolidBrush $amber
$g.FillPath($ab, (RoundRect 62 164 110 10 10))
$g.FillPath($ab, (RoundRect 62 186 74 10 10))
$g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)), (RoundRect 62 206 50 10 10))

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
