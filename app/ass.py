"""Genera subtítulos ASS (regular, karaoke, tiktok, kids) a partir de segmentos con palabras."""
from __future__ import annotations

FONTS = {
    "Arial": "Arial",
    "Segoe UI Black": "Segoe UI Black",
    "Bangers": "Bangers",
    "Luckiest Guy": "Luckiest Guy",
}

KIDS_PALETTE = ["#FF4D6D", "#FFD400", "#4CC9F0", "#80ED99", "#F72585", "#FF9F1C"]


def ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H")


def ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def esc(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def seg_words(seg: dict) -> list[dict]:
    """Palabras con tiempos; si faltan, se reparten proporcionalmente por longitud."""
    words = seg.get("words") or []
    if words:
        return words
    toks = seg["text"].split()
    if not toks:
        return []
    total = sum(len(t) for t in toks) or 1
    dur = max(seg["end"] - seg["start"], 0.01)
    out, cur = [], seg["start"]
    for t in toks:
        d = dur * len(t) / total
        out.append({"word": t, "start": cur, "end": cur + d})
        cur += d
    return out


def chunk(words: list[dict], max_words: int) -> list[list[dict]]:
    return [words[i:i + max_words] for i in range(0, len(words), max_words)]


def build_ass(segments: list[dict], width: int, height: int, o: dict) -> str:
    style = o.get("style", "regular")
    font = o.get("font") or ("Luckiest Guy" if style == "kids" else "Arial")
    size = int(height * float(o.get("size_pct", 6)) / 100)
    outline_w = float(o.get("outline_w", 3)) * height / 1080
    primary = o.get("primary", "#FFFFFF")
    highlight = o.get("highlight", "#FFD400")
    outline = o.get("outline", "#000000")
    upper = bool(o.get("uppercase", style in ("tiktok", "kids")))
    pos = o.get("pos", "bottom")
    max_words = int(o.get("max_words", {"regular": 8, "karaoke": 6, "tiktok": 3, "kids": 4}[style]))
    align = {"bottom": 2, "center": 5, "top": 8}[pos]
    margin_v = int(height * 0.08) if pos != "center" else 0
    margin_h = int(width * 0.06)
    bold = -1 if style in ("regular", "karaoke", "tiktok") else 0
    shadow = 2 if style in ("kids",) else 0

    # Primary = color "ya cantado"/resaltado; Secondary = color base (karaoke \kf)
    if style == "karaoke":
        prim, sec = ass_color(highlight), ass_color(primary)
    else:
        prim, sec = ass_color(primary), ass_color(highlight)

    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},{prim},{sec},{ass_color(outline)},{ass_color('#000000', 100)},"
        f"{bold},0,0,0,100,100,0,0,1,{outline_w:.1f},{shadow},{align},{margin_h},{margin_h},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    def fmt(w: str) -> str:
        w = esc(w)
        return w.upper() if upper else w

    lines: list[str] = []

    def add(start: float, end: float, text: str) -> None:
        if end - start < 0.02:
            end = start + 0.02
        lines.append(f"Dialogue: 0,{ts(start)},{ts(end)},Default,,0,0,0,,{text}")

    for seg in segments:
        words = seg_words(seg)
        if not words:
            continue

        if style == "regular":
            for grp in chunk(words, max_words):
                text = " ".join(fmt(w["word"].strip()) for w in grp)
                add(grp[0]["start"], grp[-1]["end"], text)

        elif style == "karaoke":
            for grp in chunk(words, max_words):
                parts = []
                for i, w in enumerate(grp):
                    nxt = grp[i + 1]["start"] if i + 1 < len(grp) else w["end"]
                    cs = max(1, int(round((nxt - w["start"]) * 100)))
                    parts.append(f"{{\\kf{cs}}}{fmt(w['word'].strip())}")
                add(grp[0]["start"], grp[-1]["end"], " ".join(parts))

        else:  # tiktok / kids: un evento por palabra, grupo visible con la palabra actual resaltada
            for gi, grp in enumerate(chunk(words, max_words)):
                for i, w in enumerate(grp):
                    start = w["start"]
                    end = grp[i + 1]["start"] if i + 1 < len(grp) else w["end"]
                    toks = []
                    for j, ww in enumerate(grp):
                        t = fmt(ww["word"].strip())
                        if style == "tiktok":
                            if j == i:
                                toks.append(f"{{\\c{ass_color(highlight)}}}{t}{{\\c{ass_color(primary)}}}")
                            else:
                                toks.append(t)
                        else:  # kids: cada palabra de un color; la actual crece
                            col = ass_color(KIDS_PALETTE[(j + gi) % len(KIDS_PALETTE)])
                            if j == i:
                                toks.append(f"{{\\c{col}\\fscx125\\fscy125}}{t}{{\\fscx100\\fscy100}}")
                            else:
                                toks.append(f"{{\\c{col}}}{t}")
                    pop = ""
                    if i == 0:
                        pop = "{\\fscx80\\fscy80\\t(0,120,\\fscx100\\fscy100)}"
                    add(start, end, pop + " ".join(toks))

    return head + "\n".join(lines) + "\n"


def build_srt(segments: list[dict]) -> str:
    def t(x: float) -> str:
        ms = int(round(max(0, x) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    out = []
    for i, s in enumerate(segments, 1):
        out.append(f"{i}\n{t(s['start'])} --> {t(s['end'])}\n{s['text'].strip()}\n")
    return "\n".join(out)
