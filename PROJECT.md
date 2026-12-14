# Suite Video (apps locales de video, 100% gratis)

## Reglas
- Solo software gratuito/open source, sin APIs de pago ni cuentas. Todo local.
- UI en español. Videos origen: español (+ traducción es↔en).
- Una app = una carpeta en `apps/` (monorepo, un solo repo de GitHub).

## Arquitectura
- `core/server.py`: servidor FastAPI único (puerto **8765**). Descubre `apps/<id>/app.json` + `router.py` (variable `router`), sirve `apps/<id>/static/` en `/<id>/`. Home en `core/static/index.html` (tarjetas desde `/api/_apps`).
- `core/common.py`: `ROOT`, `app_data(id)` → `data/<id>/`, `busy()` (evita autoapagado durante trabajos).
- Autoapagado: las páginas llaman `/api/_ping` cada 5 s; sin latidos 90 s (y sin trabajo en curso) el servidor se cierra. `SUITE_AUTOEXIT=0` lo desactiva (run.bat).
- `launcher/suite-video.vbs`: arranca servidor oculto + abre Edge `--app` (ventana propia, perfil en `data/edge-profile`). `launcher/crear-acceso-directo.ps1` crea el icono del escritorio; `make-icon.ps1` genera el `.ico`.
- `fonts/`: fuentes libres compartidas (Bangers OFL, Luckiest Guy Apache); ffmpeg usa `fontsdir=fonts` con cwd = ROOT.

## Apps
- `apps/subtitulos`: faster-whisper (CPU, int8, modelo `small` por defecto) → segmentos con palabras; Argos Translate **1.9.6** (offline; stanza parcheado en `translate.py`); ASS `regular|karaoke|tiktok|kids` + SRT; render FFmpeg al tamaño original.
- `apps/reencuadre`: `frame.py` (filtros FFmpeg crop con desplazamiento x/y, pad, blur; salida 16:9/9:16/1:1/original) + `router.py` (upload → preview PNG → render async → output). Probada con video sintético 1280x720 → 1080x1920.
- Ideas pendientes de Reencuadre: presets por plataforma, seguimiento de personaje (ver `docs/reencuadre-notas.md`).
- `apps/videoescenas` (PLANEADA, sin código): guion/idea → escenas → imagen IA con personajes consistentes + voz local → video. Diseño y fases en `docs/videoescenas-diseno.md`. Siguiente paso: fase 0 (spike de velocidad de IA local de imágenes en CPU).

## Nueva app
1. Crear `apps/<id>/` con `__init__.py`, `app.json` (`name`, `description`, `icon`), `router.py` (`router = APIRouter(prefix="/api/<id>")`), `static/index.html`.
2. Incluir en la UI el latido `setInterval(() => fetch('/api/_ping'), 5000)` y un enlace `← Suite Video` a `/`.
3. Envolver trabajos largos con `with common.busy():`.

## Decisiones / entorno
- Sin GPU NVIDIA → Whisper CPU. FFmpeg, Git y Python 3.12 (winget) instalados.
- `av` fijado <17 (faster-whisper); `argostranslate==1.9.6` (1.11 devuelve texto basura).
- Ejecutar en desarrollo: `run.bat`. Uso normal: icono «Suite Video» del escritorio.
