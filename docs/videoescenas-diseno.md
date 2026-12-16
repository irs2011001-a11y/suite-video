# Videoescenas — diseño (app `apps/videoescenas`)

Entrega un guion (o una idea) → escenas → imagen + voz por escena → video. Foco: videos infantiles para YouTube, pero cualquier contenido. UI en es/en.

## Decisiones (usuario, 2026-12-14)
- Una imagen por escena, animada (Ken Burns + transiciones). Duración = duración de la voz (o manual).
- Imágenes iniciales con **IA, con consistencia de personajes principales**. Banco gratis (Pexels/Pixabay) y propias como respaldo.
- IA local de imágenes: sin GPU, lenta. **Spike de medición** antes de apostar por ella; se descarta si no es viable.
- Guion/escenas: motor configurable, **Ollama local por defecto**, API de Claude opcional (solo si hay clave).
- Voz: síntesis local gratis (Piper u otra), es + en.
- Formatos: 16:9 y 9:16. Con voz (narrado) o sin voz (música + subtítulos).
- Editor de escenas completo: editar texto, cambiar imagen, reordenar, regenerar una escena.
- Idioma de la plataforma: es + en.
- Abierta a más módulos (audio/música, subtítulos, etc.).

## Pipeline modular (cada paso intercambiable)
`script` (texto/idea → escenas JSON) → `images` (prompt → imagen) → `voice` (texto → wav) → `render` (FFmpeg) → opcional `subtitles` (reusar `apps/subtitulos`) y `music`.

Proyecto en disco: `data/videoescenas/<proyecto>/project.json` + `scenes/NN/{image.png,voice.wav}` + `output.mp4`.

Esquema de escena: `{id, text, lang, image_prompt, image_path, voice_path, duration, motion, transition}`.
Esquema de personaje: `{name, description, style, seed, ref_images[]}` (se inyecta en cada `image_prompt` para consistencia).

## Consistencia de personajes (riesgo principal)
- Opciones a probar en el spike: prompt fijo de personaje + estilo + seed fija; img2img desde imagen de referencia; IP-Adapter/LoRA (más costoso).
- Plan: ficha de personaje + estilo global (p. ej. ilustración infantil plana) concatenados a cada prompt.
- Criterio de éxito: mismo personaje reconocible en 5 escenas seguidas.

## Spike de IA local (fase 0)
- Medir en esta PC (CPU, sin NVIDIA): modelo SD pequeño (p. ej. SD 1.5/Turbo, vía diffusers CPU o stable-diffusion.cpp), 512x512, N pasos → segundos por imagen y RAM.
- Umbral de decisión: ≤ ~2 min/imagen aceptable en cola; > 5 min → descartar y usar banco/propias.
- Registrar resultado en este archivo.

### Resultado spike (2026-12-14) — i3-7020U 2 núcleos, 16 GB, sin GPU
- Modelo `stabilityai/sd-turbo`, 512x512, 2 pasos, seed fija, `docs/spike/bench_sd.py`.
- **Velocidad: ~42 s/imagen** (la primera 102 s por calentamiento). Carga del modelo: 10 min la primera vez (descarga), segundos después. Bajo el umbral de 2 min → **viable en cola**. Un video de 20 escenas ≈ 14 min de imágenes.
- **Consistencia (solo prompt + seed): parcial.** Zorro naranja reconocible, pero el estilo cambia (escena 1 caricatura, las demás más realistas/acuarela), la bufanda azul aparece distinta y acciones como saludar/comer no se siguen bien. **No basta** para personajes fijos.
### Resultado spike 2 (consistencia, `docs/spike/bench_consistency.py`)
- **A) Estilo forzado** («flat vector cartoon, thick black outlines…») solo txt2img, seed fija: estilo **consistente**, zorro reconocible, poses sí cambian (saluda, camina); la bufanda varía (una vez verde). ~42–55 s/imagen.
- **B) img2img desde referencia** (strength 0,6, 4 pasos): identidad **casi idéntica**, pero la pose **no cambia** (ignora «dormir», «saludar»). ~52–64 s/imagen.
- Conclusión: el estilo forzado resuelve el estilo; img2img fija la identidad pero congela la pose. Camino probable: img2img con strength alto (~0,8) o híbrido (A + ref de color/bufanda en el prompt: «teal blue scarf»), y fijar colores exactos en la ficha de personaje.
- Siguiente (opcional): probar strength 0,75–0,85 e IP-Adapter. Ya es suficiente para arrancar el MVP con estilo forzado + ficha de personaje.

- (Obsoleto) probar img2img desde imagen de referencia (fuerza ~0,5–0,6) y/o estilo más forzado («flat vector cartoon, thick outlines»), y medir de nuevo. IP-Adapter solo si hace falta.

## Fases
0. Spike IA local (tiempo + calidad + consistencia).
1. MVP: script→escenas (Ollama/reglas), editor, imágenes (IA si viable + propias/banco), voz, Ken Burns + transiciones, MP4 16:9 y 9:16.
2. Subtítulos integrados, música de fondo, cola de generación en segundo plano.
3. Plantillas infantiles, fichas de personaje avanzadas, más idiomas.

## Notas
- YouTube: videos para niños se marcan "hecho para niños" en el canal (no es tarea de la app).
- Piper no tiene voces infantiles; usar narración cálida adulta.
- Ollama en CPU: modelos 3B–7B, decenas de segundos por escena.
- Usar `common.busy()` en trabajos largos y cola de jobs como en `apps/subtitulos`.

## Animación de imágenes (2026-12-14)
Por escena: `motion` (still, zoom_in, zoom_out, pan_right, pan_left, parallax_h, parallax_v) + `effect` (none, breathe, sway, float, shake) + `particles` (none, snow, rain, stars, bubbles, fireflies). Todo en `render.py`.
- Efectos: expresiones `zoompan` (sway añade `rotate`); suman a la cámara. ~1-5 s por clip de 3 s.
- Partículas: numpy → vídeo sobre negro mezclado con `blend=screen` en RGB (`gbrp`; en YUV deforma colores). ~4-9 s por clip de 3 s.
- Paralaje 2.5D: Depth-Anything-V2-Small (HF, ~100 MB, `depthworker.py`, mapa guardado `depth_<rev>.png`) + desplazamiento por píxel en numpy (órbita de 5 s). ~12 s por clip de 5 s; mapa de profundidad automático al renderizar. Limitación: leve halo en bordes del personaje.
- Video IA real (imagen→video): **no implementado**. SVD (stabilityai) es modelo con acceso restringido (requiere cuenta HF y aceptar licencia) y ~4 GB; en CPU de 2 núcleos sería de decenas de minutos por clip. Pendiente de decisión del usuario.
- **Capas (`layers.py`, motions `layers_hop` / `layers_idle`)**: usa el mapa de profundidad para aislar al personaje (componente conexa «cercana» más próxima al centro, umbral Otsu), rellena el fondo tras él (inpaint push-pull) y anima por separado: personaje con salto/rotación/escala con pivote en los pies (`hop`) o respiración y balanceo (`idle`); fondo con ondulación de «viento» según lejanía. Probado con zorro y elefante: el elefante se aísla bien; en el zorro pueden moverse matas pegadas. ~30-45 s por clip de 4 s (lento; optimizable). Limitación: movimiento de recorte, no patas/boca animadas. Sin sujeto central claro falla con mensaje.
- Búsqueda de video IA real (2026-12-14): no hay modelo i2v confirmado para CPU sin GPU con 16 GB. Wan 2.1 1.3B es solo texto→video; LTX-Video es el único candidato, sin cifras en CPU. Descartado por ahora.

## Especificación Guía / Studio (usuario, 2026-12-14)
- **Guía** (asistente): idea o guion → ideas sugeridas → formato 16:9 / 9:16 / 1:1 → nº de escenas → estilo visual (lista de ~29) → personajes (desde guion, subir, biblioteca) → organizador de escenas (prompt, personajes, voz, añadir) → voz (narrador o por personaje; estilos estándar, amigable, profesional, energético, calmado, dramático, educativo, podcast; prompt opcional) → música (subida/biblioteca; estilos; generada = no viable en CPU) → resumen (escenas, duración, personajes, tiempo estimado) → "Crear video" con progreso por etapa y por escena → exportar 720p/1080p/2K, 24/30/60 FPS, calidad borrador/media/alta/ultra.
- **Studio** (editor): formato, panel de escenas con selector de imagen/video, voces (velocidad, volumen, sincronizar), guion propio, subtítulos, capas de texto e imagen con animación y tiempos, efectos con intensidad y "sincronizar todo", transiciones, vista previa con línea de tiempo, exportar.
- Fases: 1 Guía ✅ · 2 Studio básico ✅ · 3 Studio avanzado (capas, línea de tiempo) ✅ · 4 Extras (Ollama, ampliador) ✅ · IP-Adapter descartado.

## Fase 1 implementada (2026-12-14)
- `static/index.html` = portada con tarjetas Guía / Studio + proyectos recientes; `guia.html` asistente de 6 pasos; `studio.html` = editor MVP (+1:1, transición por escena).
- `catalog.py`: estilos visuales (prompts sin marcas), estilos de voz/música, transiciones (xfade), resoluciones, calidad (preset/crf x264), ideas es/en.
- Voz: **Piper 1.9.1** en `data/piper/venv` (aislado) + 9 modelos en `data/piper/voices` (~560 MB): es_MX claude/ald, es_AR daniela, es_ES sharvard (2 hablantes), en_US amy/ryan/kristin/libritts_r (6 hablantes elegidos). `ttsworker.py` sintetiza en lote; estilos = length/noise de Piper + filtro FFmpeg (tono, compresión, eco). SAPI queda de respaldo. Id de voz: `piper:<modelo>[#n]` / `sapi:<es|en>`. ~2,5 s por voz.
- Proyecto: `characters[]` (con imagen y voz propias), `voice{mode,narrator,style,speed,volume,prompt}`, `music{id,volume,duck}`, `export{resolution,fps,quality}`; escena: `characters[]`, `speaker`, `transition`, `video`, `voice_key` (detecta voz desactualizada). Proyectos antiguos se migran al leer (`norm`).
- Bibliotecas compartidas: `data/videoescenas/library/{characters,music}`.
- Render: `render.configure()` fija tamaño/FPS/calidad por trabajo; `assemble()` une con xfade + acrossfade; `add_music()` en bucle con ducking (sidechaincompress) y fundido final; video propio por escena (recorta/repite).
- `/build` = imágenes faltantes → voces desactualizadas → clips → transiciones → música; `/plan` estima tiempo (medido: 3 escenas 720p borrador 34 s; 1080p ≈ 60 s).
- Sin Ollama: escenas por reglas con nº objetivo (`split_count`), personajes por nombres repetidos (`find_names`). Idea→guion requiere Ollama.
- Limitación conocida: Argos traduce nombres en el prompt (Luna → Moon).

## Fase 2 implementada (2026-12-15): Studio básico
- `studio.html` rediseñado: lista de escenas (izq.), vista previa + "Crear y exportar" + guion (centro), panel por escena con pestañas Imagen / Video / Voz / Texto / Animación (der.). Biblioteca de medios en modal.
- Movimientos nuevos (`render.py`): slide_up/down, ken_burns, drift, tilt, rotate3d (`perspective` eval=frame), pulse, vortex, bounce. Escena `intensity` 0–2 escala movimiento y efecto. Giros: zoompan a tamaño × `_cover(θ)` → `rotate` → `crop` (sin esquinas negras).
- Subtítulos quemados: ASS por clip (libass, `subtitles=subs.ass` con cwd = carpeta del clip), troceo por puntuación y tiempo proporcional a caracteres dentro de la voz. Proyecto `subtitles{enabled,position,size,look}`; escena `caption` (vacío = narración).
- Voz por escena: `voice_id`, `speed`, `volume` (null = del proyecto) + "Sincronizar a todas"; audio propio `upload.*` (`voice_src=upload`, no se regenera; volumen aplicado en render).
- Imagen de referencia: `ref` + `ref_strength` → img2img SD-Turbo (`imgworker.py`, 4 pasos × fuerza). Fuentes: subir, imagen actual, retrato de personaje. ~3-4 min la primera (carga de modelo).
- Endpoints: `scenes/{sid}/reference` (POST/DELETE), `reference/from`, `audio` (POST/DELETE), `preview` (720p borrador, ~6 s), `use_media`; `library/media?kind=image|video` + `library/media/file?src=`.
- "Aplicar a todas" para movimiento+intensidad, efecto+partículas, transición, duración y voz.

## Fase 3 implementada (2026-12-15): capas y línea de tiempo
- Escena `layers[]` (máx. 30): `{id, type: text|image, text, src: assets/…, x, y (centro, 0–1 del cuadro), size (texto: × lado corto; imagen: × ancho), font, color, box_color, bold, look: outline|box|none, opacity, float (imagen), start, end (s en la escena; 0 = hasta el final), anim_in, anim_out}`. Validadas en `router.clean_layer` (src solo `assets/`).
- Texto: eventos ASS en el mismo `subs.ass` de los subtítulos (`render.write_ass`), estilos `L`/`LB`; entradas fade, slide_*, zoom, pop (`\t` escala), typewriter (caracteres pendientes con `\alpha&HFF&`, posición estable); salidas fade, zoom. Fuentes Windows: Arial, Segoe UI, Verdana, Trebuchet MS, Georgia, Impact, Comic Sans MS, Courier New.
- Imagen: `-loop 1` + `overlay` con `enable=between(t,…)`, fundido alfa, deslizamiento por expresión de `t`, flotación senoidal (`render.image_layer_filters`).
- Imágenes de capa en `projects/<id>/assets/` (`POST assets`, `POST assets/from_media`); también aparecen en la biblioteca de medios.
- Studio: pestaña Capas (editar, 9 posiciones, duplicar, copiar a todas, ordenar), arrastre de capas sobre el escenario, línea de tiempo (escenas proporcionales con marca de transición, pista de voz, barras de capas arrastrables y redimensionables, cursor) y reproducción aproximada en el navegador (CSS imita movimientos y animaciones; audio de la voz). El render real sigue siendo FFmpeg.
- Medido: clip 4 s con 3 textos + 1 imagen + subtítulos ≈ 7 s (720p ultrafast); proyecto 2 escenas 9:16 ≈ 22 s.

## Fase 4 implementada (2026-12-16): Ollama y ampliador
- Ollama 0.40.22 instalado (instalador oficial firmado, `%LOCALAPPDATA%\Programs\Ollama`) + modelo `qwen2.5:3b` (1,9 GB). La suite usa el primer modelo de `/api/tags`.
- Medido (i3, CPU): idea→guion 4 escenas ≈ 36–39 s; detectar personajes ≈ 11 s; mejorar prompt de una escena ≈ 13–20 s.
- `scripts.llm_scenes` exige prompts en inglés; si un prompt sale en español (`looks_english`), segunda pasada `llm_translate_prompts`. Igual en `llm_image_prompt`.
- Studio: botón "✨ Mejorar prompt con IA" (`POST scenes/{sid}/prompt_ai`, no guarda; rellena el campo).
- Ampliador: Real-ESRGAN `realesr-general-x4v3.pth` (4,9 MB, `data/upscale/`), arquitectura SRVGGNetCompact escrita en `upworker.py` (sin pip extra; corre en `data/spike/venv`), por mosaicos de 256 px. ×4 y luego máx. 2560 px de ancho; imágenes ≥ 1280 px no se tocan.
- Medido: 640×360 → 2560×1440 ≈ 13 s (+ carga ≈ 10 s); 1536×1024 ≈ 69 s (por eso se omiten las grandes).
- Proyecto `upscale` (por defecto true): tras generar imágenes IA se amplían en el mismo trabajo. `POST /projects/{pid}/upscale` (Select) amplía las existentes (también subidas pequeñas; JPG → PNG). Studio: "Ampliar ×4" (escena), "Ampliar todas" y casilla en "Crear y exportar".
- IP-Adapter descartado: solo existe para SD 1.5/SDXL, no para SD-Turbo (SD 2.1). La consistencia se cubre con imagen de referencia (img2img) + ficha de personaje.
