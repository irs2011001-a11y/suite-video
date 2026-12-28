# Suite Video (apps locales de video, 100% gratis)

## Reglas
- Solo software gratuito/open source, sin APIs de pago ni cuentas. Todo local. Única excepción: `mivoz`, que usa internet (modelos gratuitos de OpenRouter).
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
- `apps/videoescenas` (MVP): proyecto (`data/videoescenas/projects/<id>/project.json`) → escenas (`scripts.py`: reglas sin IA, Ollama opcional si está instalado) → imágenes IA locales (`images.py` + `imgworker.py`, SD-Turbo CPU ~1-2 min/imagen, proceso aparte con `data/spike/venv`; estilo forzado + ficha de personaje + semilla fija) o subidas → voz (`voice.py`, Windows SAPI: es-MX Sabina / en-US Zira) → render (`render.py`: por escena cámara zoom/paneo/quieta + efecto respirar/balanceo/flotar/temblor + partículas nieve/lluvia/estrellas/burbujas/luciérnagas o paralaje 2.5D / animación por capas (`layers.py`) con `depth.py`; fundido y concat; 1280x720 o 720x1280). Un solo trabajo a la vez (409 si hay otro). UI es/en con editor de escenas. **Fase 1 (Guía)**: portada `index.html` → `guia.html` (asistente 6 pasos) / `studio.html` (editor); `catalog.py` (estilos, transiciones, calidad); voz Piper en `data/piper/venv` + `data/piper/voices` (`ttsworker.py`, estilos, voz por personaje; SAPI de respaldo); 1:1, 720p/1080p/2K, FPS, calidad, transiciones xfade, música de biblioteca con ducking, video propio por escena, `/build` y `/plan`. Diseño y spikes en `docs/videoescenas-diseno.md`.
  - Pendiente: Piper (voces mejores), Ollama (guion desde idea), upscale de imágenes (se generan a 640x360), subtítulos y música, img2img/IP-Adapter para identidad, cola de generación.
- `apps/quitamarcas`: `clean.py` + `router.py`. Zonas (rect en px del original + rango `start`/`end` s) dibujadas sobre un fotograma; métodos `delogo` (FFmpeg, rápido; zona sin tocar bordes), `inpaint` (OpenCV Telea por fotograma vía pipes rawvideo, audio copiado; `precise`: máscara solo con píxeles estables/destacados de la marca) y `blur`. `detect()` sugiere zonas: bordes fijos (std baja) en ~40 fotogramas, prioriza esquinas. Un render a la vez (409). Probado con video AIReel 1152x640 48fps: delogo ~7 s, inpaint ~20 s por 5 s de video. Requiere `opencv-python-headless`.
  - Pendiente: relleno IA (LaMa CPU), seguimiento de marcas móviles, procesar varios videos en lote.

- `apps/mivoz`: texto → voz. `cloud.py` llama al Worker de Cloudflare `https://mi-voz.mi-voz.workers.dev` (repo aparte `mi-voz`; `MIVOZ_URL` lo cambia), que guarda la API key de OpenRouter. El PIN se escribe en la UI y queda sin cifrar en `data/mivoz/config.json`; audios en `data/mivoz/audios/<id>/`. Fish da MP3 (con velocidad); HeyGen da PCM que se guarda como WAV. Cupo gratis compartido con el celular (50/día).
  - Pendiente: ofrecer estas voces en el selector de Videoescenas (hoy: descargar y subir como audio propio).

## Nueva app
1. Crear `apps/<id>/` con `__init__.py`, `app.json` (`name`, `description`, `icon`: emoji o ruta de imagen como `/<id>/icon.png`), `router.py` (`router = APIRouter(prefix="/api/<id>")`), `static/index.html`.
2. Incluir en la UI el latido `setInterval(() => fetch('/api/_ping'), 5000)` y un enlace `← Suite Video` a `/`.
3. Envolver trabajos largos con `with common.busy():`.

## Decisiones / entorno
- Sin GPU NVIDIA → Whisper CPU. FFmpeg, Git y Python 3.12 (winget) instalados.
- `av` fijado <17 (faster-whisper); `argostranslate==1.9.6` (1.11 devuelve texto basura).
- Ejecutar en desarrollo: `run.bat`. Uso normal: icono «Suite Video» del escritorio.
