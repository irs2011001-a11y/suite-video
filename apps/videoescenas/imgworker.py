"""Worker de imágenes: se ejecuta con el Python del entorno de IA (torch+diffusers), no con el .venv de la suite.
Uso: python imgworker.py <jobs.json> <cache_dir>
jobs.json: [{"prompt":..., "out":..., "seed":42, "w":640, "h":360}]. Imprime 'DONE <i>' por imagen."""
import json
import sys

import torch
from diffusers import AutoPipelineForText2Image

jobs = json.load(open(sys.argv[1], encoding="utf-8"))
torch.set_num_threads(4)
pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sd-turbo", torch_dtype=torch.float32, cache_dir=sys.argv[2])
pipe.set_progress_bar_config(disable=True)
print("LOADED", flush=True)
for i, j in enumerate(jobs):
    g = torch.Generator("cpu").manual_seed(int(j.get("seed", 42)))
    img = pipe(j["prompt"], num_inference_steps=2, guidance_scale=0.0,
               height=int(j["h"]), width=int(j["w"]), generator=g).images[0]
    img.save(j["out"])
    print(f"DONE {i}", flush=True)
