"""Spike: mide tiempo de SD-Turbo en CPU y prueba consistencia de un personaje.
Uso: data/spike/venv/Scripts/python.exe docs/spike/bench_sd.py [steps] [size]
Salida: data/spike/out/*.png y data/spike/results.json
"""
import json, sys, time
from pathlib import Path

import torch
from diffusers import AutoPipelineForText2Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "spike" / "out"
OUT.mkdir(parents=True, exist_ok=True)
steps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
size = int(sys.argv[2]) if len(sys.argv) > 2 else 512

torch.set_num_threads(4)
t0 = time.time()
pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sd-turbo", torch_dtype=torch.float32, cache_dir=str(ROOT / "data" / "spike" / "hf")
)
pipe.set_progress_bar_config(disable=True)
load_s = time.time() - t0

CHAR = "Luna, a small friendly orange fox cub with big green eyes and a blue scarf"
STYLE = "children's book illustration, flat colors, soft shapes, white background"
scenes = [
    "walking in a green forest",
    "sitting by a river looking at fish",
    "sleeping under a big tree at night with stars",
    "waving hello to a rabbit",
    "eating an apple at a picnic",
]
results = {"load_s": round(load_s, 1), "steps": steps, "size": size, "images": []}
for i, s in enumerate(scenes):
    prompt = f"{CHAR}, {s}, {STYLE}"
    g = torch.Generator("cpu").manual_seed(42)
    t = time.time()
    img = pipe(prompt, num_inference_steps=steps, guidance_scale=0.0,
               height=size, width=size, generator=g).images[0]
    dt = time.time() - t
    f = OUT / f"scene{i+1}_s{steps}_{size}.png"
    img.save(f)
    results["images"].append({"scene": s, "seconds": round(dt, 1), "file": f.name})
    print(f"{f.name}: {dt:.1f}s", flush=True)
(ROOT / "data" / "spike" / "results.json").write_text(json.dumps(results, indent=1))
print("load", round(load_s, 1), "s")
