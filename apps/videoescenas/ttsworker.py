"""Worker de voz Piper (corre en data/piper/venv). Uso: python ttsworker.py jobs.json
jobs: [{model, text, out, speaker, length_scale, noise_scale, noise_w, silence}] → imprime 'DONE i' por voz."""
import json
import sys
import wave

from piper_tts import PiperVoice, SynthesisConfig

jobs = json.load(open(sys.argv[1], encoding="utf-8"))
loaded: dict = {}
for i, j in enumerate(jobs):
    v = loaded.get(j["model"]) or loaded.setdefault(j["model"], PiperVoice.load(j["model"]))
    cfg = SynthesisConfig(speaker_id=j.get("speaker"), length_scale=j.get("length_scale"),
                          noise_scale=j.get("noise_scale"), noise_w_scale=j.get("noise_w"),
                          sentence_silence=j.get("silence", 0.25))
    with wave.open(j["out"], "wb") as w:
        v.synthesize_wav(j["text"], w, syn_config=cfg)
    print(f"DONE {i}", flush=True)
