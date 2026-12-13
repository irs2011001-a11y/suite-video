"""Traducción offline gratuita con Argos Translate (modelos descargados una vez)."""
from __future__ import annotations


def _patch_sentence_splitter() -> None:
    """Argos 1.9 usa stanza para dividir oraciones y falla con su resources.json actual.
    Cada segmento ya es corto, así que lo tratamos como una sola oración."""
    import types

    import argostranslate.translate as tr

    def fake_pipeline(**_kw):
        def run(text: str):
            return types.SimpleNamespace(sentences=[types.SimpleNamespace(text=text)])
        return run

    tr.stanza.Pipeline = fake_pipeline


def ensure_pair(src: str, dst: str, progress) -> None:
    import argostranslate.package as pkg
    import argostranslate.translate as tr

    installed = tr.get_installed_languages()
    codes = {l.code: l for l in installed}
    if src in codes and dst in codes and codes[src].get_translation(codes[dst]):
        return
    progress("Descargando modelo de traducción (una sola vez)…", 0.05)
    pkg.update_package_index()
    for p in pkg.get_available_packages():
        if p.from_code == src and p.to_code == dst:
            pkg.install_from_path(p.download())
            return
    raise RuntimeError(f"No hay modelo de traducción {src}->{dst}")


def split_words(text: str, start: float, end: float) -> list[dict]:
    toks = text.split()
    if not toks:
        return []
    total = sum(len(t) for t in toks) or 1
    cur, out = start, []
    for t in toks:
        d = (end - start) * len(t) / total
        out.append({"word": t, "start": round(cur, 3), "end": round(cur + d, 3)})
        cur += d
    return out


def translate_segments(segments: list[dict], src: str, dst: str, progress) -> list[dict]:
    import argostranslate.translate as tr

    _patch_sentence_splitter()
    ensure_pair(src, dst, progress)
    out = []
    n = max(len(segments), 1)
    for i, s in enumerate(segments):
        text = tr.translate(s["text"], src, dst)
        out.append({
            "start": s["start"],
            "end": s["end"],
            "text": text,
            "words": split_words(text, s["start"], s["end"]),
        })
        progress("Traduciendo…", 0.1 + 0.88 * (i + 1) / n)
    return out
