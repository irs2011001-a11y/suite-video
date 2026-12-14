"""Worker de profundidad (entorno de IA, no el .venv de la suite). Depth-Anything-V2-Small (~100 MB, CPU).
Uso: python depthworker.py <jobs.json> <cache_dir>   jobs: [{"image":..., "out":...}]"""
import json
import os
import sys

import numpy as np
import torch
from PIL import Image
from transformers import pipeline

jobs = json.load(open(sys.argv[1], encoding="utf-8"))
os.environ["HF_HOME"] = sys.argv[2]
torch.set_num_threads(4)
pipe = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=-1)
print("LOADED", flush=True)
for i, j in enumerate(jobs):
    d = pipe(Image.open(j["image"]).convert("RGB"))["predicted_depth"]
    a = d.squeeze().cpu().numpy().astype(np.float32)
    a = (a - a.min()) / max(float(a.max() - a.min()), 1e-6)
    Image.fromarray((a * 255).astype(np.uint8)).save(j["out"])
    print(f"DONE {i}", flush=True)
