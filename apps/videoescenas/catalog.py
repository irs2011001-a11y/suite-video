"""Catálogos de la Guía: estilos visuales (prompts), estilos de voz/música, transiciones, exportación e ideas."""
from __future__ import annotations

import random

# id → (es, en, prompt en inglés para la IA de imágenes)
VISUAL_STYLES = {
    "pixar3d": ("3D película animada", "3D animated movie", "3D animated family movie still, soft global illumination, expressive cute characters, vibrant colors"),
    "cartoon": ("Caricatura", "Cartoon", "flat vector cartoon, thick black outlines, solid bright colors, simple shapes, children's book illustration"),
    "papercraft": ("Papel recortado", "Paper craft", "paper craft diorama, layered cut paper, handmade texture, soft shadows"),
    "animated3d": ("3D animado", "Animated 3D", "stylized 3D render, smooth shading, colorful, cinematic lighting"),
    "blocks": ("Bloques de construcción", "Building blocks", "made of plastic toy building bricks, toy photography, bright primary colors"),
    "stickman": ("Monigote", "Stick man", "simple stick figure drawing, black lines on white paper, minimal doodle"),
    "voxel": ("Mundo de cubos (tipo Minecraft)", "Blocky voxel world", "blocky voxel game world, cubic pixelated textures, square trees"),
    "christmas": ("Navidad", "Christmas", "cozy christmas illustration, snow, warm lights, red and green, festive"),
    "lowpoly": ("Low poly", "Low poly", "low poly 3D art, faceted geometric shapes, flat shading, pastel colors"),
    "urban": ("Caricatura urbana", "Urban cartoon", "urban street cartoon, graffiti colors, bold outlines, hip hop vibe"),
    "retroblue": ("Retro azul", "Retro blue", "retro illustration, blue monochrome palette, halftone print texture, 1960s"),
    "anime": ("Anime", "Anime", "anime style, cel shading, detailed background, vivid colors"),
    "storybook": ("Libro de cuentos", "Storybook", "classic storybook illustration, gouache, soft warm colors, whimsical"),
    "classicdisney": ("Clásico animado", "Classic animation", "classic 1950s hand-drawn animation still, painted backgrounds, soft colors"),
    "clay": ("Plastilina", "Claymation", "claymation, plasticine stop motion characters, fingerprint texture, miniature set"),
    "sketch": ("Boceto", "Sketch", "pencil sketch, graphite shading, hand-drawn lines on paper"),
    "watercolor": ("Acuarela", "Watercolor", "watercolor painting, soft washes, paper texture, gentle colors"),
    "comic": ("Cómic", "Comic book", "comic book art, bold ink lines, halftone dots, dynamic colors"),
    "chibi": ("Chibi", "Chibi", "chibi style, super deformed cute characters, big heads, pastel colors"),
    "manga": ("Manga", "Manga", "black and white manga panel, screentone, ink lines"),
    "oil": ("Óleo", "Oil painting", "oil painting, thick brush strokes, rich colors, canvas texture"),
    "surreal": ("Surrealista", "Surrealist", "surrealist painting, dreamlike, impossible scenery, melting forms"),
    "ukiyoe": ("Ukiyo-e", "Ukiyo-e", "ukiyo-e japanese woodblock print, flat colors, fine outlines"),
    "expressionist": ("Expresionista", "Expressionist", "expressionist painting, bold distorted forms, intense colors"),
    "vaporwave": ("Vaporwave", "Vaporwave", "vaporwave aesthetic, pink and teal neon, retro 80s computer graphics"),
    "synthwave": ("Synthwave", "Synthwave", "synthwave, neon grid, sunset gradient, retro futuristic 80s"),
    "isometric": ("Isométrico", "Isometric", "isometric 3D illustration, miniature world, clean colors"),
    "pixel": ("Pixel art", "Pixel art", "pixel art, 16-bit retro game sprite style, limited palette"),
    "openworld": ("Videojuego realista", "Realistic game", "realistic open world video game screenshot, sunny city, cinematic, highly detailed"),
}
DEFAULT_STYLE = "cartoon"

VOICE_STYLES = {  # claves = voice.STYLES
    "standard": ("Estándar", "Standard"), "friendly": ("Amigable y suave", "Friendly & soft"),
    "professional": ("Profesional", "Professional"), "energetic": ("Energético", "Energetic"),
    "calm": ("Calmado", "Calm"), "dramatic": ("Dramático", "Dramatic"), "educational": ("Educativo", "Educational"),
    "podcast": ("Podcast", "Podcast"),
}

MUSIC_STYLES = {
    "standard": ("Estándar", "Standard"), "cinematic": ("Cinemático", "Cinematic"), "upbeat": ("Alegre", "Upbeat"),
    "lofi": ("Lo-fi", "Lo-fi"), "emotional": ("Emocional", "Emotional"), "tech": ("Tecnológico", "Tech"),
    "peaceful": ("Tranquilo", "Peaceful"), "jazz": ("Jazz", "Jazz"), "retro": ("Retro", "Retro"),
}

# id → (es, en, nombre en xfade de FFmpeg)
TRANSITIONS = {
    "none": ("Corte", "Cut", None), "fade": ("Fundido a negro", "Fade", "fadeblack"),
    "crossfade": ("Fundido cruzado", "Crossfade", "fade"), "dissolve": ("Disolver", "Dissolve", "dissolve"),
    "slide_left": ("Deslizar ←", "Slide left", "slideleft"), "slide_right": ("Deslizar →", "Slide right", "slideright"),
    "slide_up": ("Deslizar ↑", "Slide up", "slideup"), "slide_down": ("Deslizar ↓", "Slide down", "slidedown"),
    "wipe_left": ("Barrido ←", "Wipe left", "wipeleft"), "wipe_right": ("Barrido →", "Wipe right", "wiperight"),
    "zoom_in": ("Zoom adentro", "Zoom in", "zoomin"), "zoom_out": ("Zoom afuera (círculo)", "Zoom out (circle)", "circleopen"),
}
TRANSITION_SEC = 0.5

RESOLUTIONS = {"720": 720, "1080": 1080, "1440": 1440}       # 1440 = 2K
QUALITY = {  # preset x264, crf
    "draft": ("ultrafast", 28), "medium": ("veryfast", 23), "high": ("medium", 20), "ultra": ("slow", 17),
}
FPS_OPTIONS = [24, 30, 60]

IDEAS = {
    "es": ["Un zorrito que tiene miedo a la oscuridad descubre que las estrellas lo acompañan",
           "Los colores del arcoíris se pelean y aprenden a trabajar juntos",
           "Una gotita de agua viaja por el ciclo del agua",
           "Un dinosaurio bebé busca a su mamá por la selva",
           "Aprendemos a contar del 1 al 10 con animales de la granja",
           "Un robot que quiere aprender a bailar",
           "La tortuga que quería ganar la carrera a la luna",
           "Por qué hay que lavarse los dientes: la aventura de Dientín",
           "Las 4 estaciones contadas por un árbol",
           "Un pingüino que viaja al desierto",
           "Datos curiosos del sistema solar para niños",
           "Una niña y su perro buscan un tesoro en el parque"],
    "en": ["A little fox afraid of the dark discovers the stars keep him company",
           "The rainbow colors argue and learn to work together",
           "A tiny water drop travels through the water cycle",
           "A baby dinosaur looks for its mom in the jungle",
           "Let's count from 1 to 10 with farm animals",
           "A robot who wants to learn to dance",
           "The turtle who wanted to race to the moon",
           "Why we brush our teeth: Toothy's adventure",
           "The four seasons told by a tree",
           "A penguin who travels to the desert",
           "Fun solar system facts for kids",
           "A girl and her dog hunt for treasure in the park"],
}


def style_prompt(style_id: str, custom: str = "") -> str:
    if style_id == "custom":
        return custom
    return VISUAL_STYLES.get(style_id, VISUAL_STYLES[DEFAULT_STYLE])[2]


def ideas(lang: str, n: int = 4) -> list[str]:
    return random.sample(IDEAS.get(lang, IDEAS["es"]), n)


def public() -> dict:
    """Catálogo para la interfaz."""
    lab = lambda d: {k: {"es": v[0], "en": v[1]} for k, v in d.items()}  # noqa: E731
    return {"visual_styles": lab(VISUAL_STYLES), "voice_styles": lab(VOICE_STYLES), "music_styles": lab(MUSIC_STYLES),
            "transitions": lab(TRANSITIONS), "resolutions": list(RESOLUTIONS), "quality": list(QUALITY),
            "fps": FPS_OPTIONS, "default_style": DEFAULT_STYLE}
