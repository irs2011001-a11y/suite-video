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
