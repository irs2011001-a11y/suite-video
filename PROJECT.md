# Subtítulos para video (app local, 100% gratis)

## Reglas
- Solo software gratuito/open source, sin APIs de pago ni cuentas. Todo local.
- Idioma de UI: español. Videos origen: español (+ traducción es↔en).

## Arquitectura
- `app/main.py` FastAPI: upload → transcribe → translate → preview/render. Jobs en `jobs/<id>/` (ignorado en git).
- `app/transcribe.py` faster-whisper (CPU, int8, `word_timestamps`). Modelo por defecto `small`.
- `app/translate.py` Argos Translate offline (modelo se descarga una vez). Palabras traducidas se reparten por longitud.
- `app/ass.py` genera ASS: estilos `regular`, `karaoke` (\kf), `tiktok` (palabra resaltada), `kids` (colores + pop). También SRT.
- `app/render.py` FFmpeg: reencuadre `blur|crop|pad` a 16:9, 9:16, 1:1 u original + `ass` filter con `fontsdir=fonts`.
- `static/index.html` UI única (vanilla JS).
- `fonts/` fuentes libres (Bangers OFL, Luckiest Guy Apache).

## Ejecutar
`run.bat` → http://127.0.0.1:8000

## Decisiones
- Sin GPU NVIDIA → Whisper CPU. FFmpeg y Git ya instalados; Python 3.12 instalado vía winget.
- Rutas a FFmpeg relativas al ROOT (cwd) para evitar escapes de `C:` en el filtro `ass`.
