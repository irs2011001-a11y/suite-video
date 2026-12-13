# Notas para la futura app «Reencuadre» (cambio de formato de pantalla)

Código probado, sacado de la primera versión de Subtítulos (commit `90b7fdd`, `app/render.py`).

Tamaños de salida: `16:9 = 1920x1080`, `9:16 = 1080x1920`, `1:1 = 1080x1080`, u original (dimensiones pares).

Filtros FFmpeg (`W,H` = tamaño de salida):

- **crop** (recortar al centro):
  `[0:v]scale=W:H:force_original_aspect_ratio=increase,crop=W:H,setsar=1[v]`
- **pad** (barras negras):
  `[0:v]scale=W:H:force_original_aspect_ratio=decrease,pad=W:H:(ow-iw)/2:(oh-ih)/2:black,setsar=1[v]`
- **blur** (fondo desenfocado + video completo al centro, recomendado para 9:16):
  `[0:v]split[a][b];[a]scale=W:H:force_original_aspect_ratio=increase,crop=W:H,boxblur=30:5[bg];[b]scale=W:H:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]`

Codec de salida: `-c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart`.

Ideas: recorte manual con desplazamiento horizontal (seguir al personaje), presets por plataforma.
Para crear la app: copiar `apps/subtitulos` como plantilla (`app.json` + `router.py` + `static/`).
