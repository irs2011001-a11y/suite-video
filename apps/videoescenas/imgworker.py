"""Worker de imágenes: se ejecuta con el Python del entorno de IA (torch+diffusers), no con el .venv de la suite.
Uso: python imgworker.py <jobs.json> <cache_dir>
jobs.json: [{"prompt":..., "out":..., "seed":42, "w":640, "h":360, "init": ruta opcional, "strength": 0.6}].
Con "init" usa imagen de referencia (img2img). Imprime 'DONE <i>' por imagen."""
import json
import sys

import torch
from diffusers import AutoPipelineForImage2Image, AutoPipelineForText2Image
from PIL import Image

jobs = json.load(open(sys.argv[1], encoding="utf-8"))
torch.set_num_threads(4)
pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sd-turbo", torch_dtype=torch.float32, cache_dir=sys.argv[2])
pipe.set_progress_bar_config(disable=True)
i2i = None
print("LOADED", flush=True)
for i, j in enumerate(jobs):
    g = torch.Generator("cpu").manual_seed(int(j.get("seed", 42)))
    w, h = int(j["w"]), int(j["h"])
    if j.get("init"):
        if i2i is None:
            i2i = AutoPipelineForImage2Image.from_pipe(pipe)
            i2i.set_progress_bar_config(disable=True)
        s = min(max(float(j.get("strength", 0.6)), 0.25), 0.95)
        ref = Image.open(j["init"]).convert("RGB")
        # recorta al formato de salida antes de escalar
        r_out, r_in = w / h, ref.width / ref.height
        if r_in > r_out:
            nw = int(ref.height * r_out)
            ref = ref.crop(((ref.width - nw) // 2, 0, (ref.width + nw) // 2, ref.height))
        else:
            nh = int(ref.width / r_out)
            ref = ref.crop((0, (ref.height - nh) // 2, ref.width, (ref.height + nh) // 2))
        ref = ref.resize((w, h), Image.LANCZOS)
        # SD-Turbo: pasos efectivos = pasos * fuerza (>= 1)
        img = i2i(j["prompt"], image=ref, strength=s, num_inference_steps=4, guidance_scale=0.0,
                  generator=g).images[0]
    else:
        img = pipe(j["prompt"], num_inference_steps=2, guidance_scale=0.0, height=h, width=w, generator=g).images[0]
    img.save(j["out"])
    print(f"DONE {i}", flush=True)
