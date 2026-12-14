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
