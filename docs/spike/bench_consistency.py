"""Spike 2: consistencia de personaje. A) estilo forzado txt2img; B) img2img desde referencia.
Uso: data/spike/venv/Scripts/python.exe docs/spike/bench_consistency.py
Salida: data/spike/out2/{ref,A_n,B_n}.png y results2.json
"""
import json, time
from pathlib import Path

import torch
from diffusers import AutoPipelineForText2Image, AutoPipelineForImage2Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "spike" / "out2"
OUT.mkdir(parents=True, exist_ok=True)
torch.set_num_threads(4)

t0 = time.time()
t2i = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sd-turbo", torch_dtype=torch.float32, cache_dir=str(ROOT / "data" / "spike" / "hf"))
t2i.set_progress_bar_config(disable=True)
i2i = AutoPipelineForImage2Image.from_pipe(t2i)
i2i.set_progress_bar_config(disable=True)
res = {"load_s": round(time.time() - t0, 1), "runs": []}

CHAR = "Luna, a cute orange fox cub with big green eyes, wearing a blue scarf"
STYLE = "flat vector cartoon, thick black outlines, solid bright colors, simple shapes, children's book, plain light background"
scenes = ["walking happily", "sitting and smiling", "sleeping curled up", "waving hello with one paw"]


def run(tag, fn):
    t = time.time()
    img = fn()
    dt = round(time.time() - t, 1)
    img.save(OUT / f"{tag}.png")
    res["runs"].append({"tag": tag, "seconds": dt})
    print(tag, dt, flush=True)
    return img


g = lambda: torch.Generator("cpu").manual_seed(42)
ref = run("ref", lambda: t2i(f"{CHAR}, standing front view, {STYLE}", num_inference_steps=2,
                             guidance_scale=0.0, height=512, width=512, generator=g()).images[0])
for i, s in enumerate(scenes, 1):
    p = f"{CHAR}, {s}, {STYLE}"
    run(f"A_{i}", lambda: t2i(p, num_inference_steps=2, guidance_scale=0.0,
                              height=512, width=512, generator=g()).images[0])
    run(f"B_{i}", lambda: i2i(p, image=ref, strength=0.6, num_inference_steps=4,
                              guidance_scale=0.0, generator=g()).images[0])
(ROOT / "data" / "spike" / "results2.json").write_text(json.dumps(res, indent=1))
print("fin")
