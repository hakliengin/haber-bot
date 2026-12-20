"""Tema ve çizim yardımcıları + karusel/deprem kartları (Pillow, ücretsiz)."""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from .core import FONTS, OUT, SETTINGS

T = SETTINGS["theme"]
TZ = ZoneInfo("Europe/Istanbul")
CAT_LABEL = {"gundem": "GÜNDEM", "siyaset": "SİYASET", "ekonomi": "EKONOMİ", "deprem": "DEPREM",
             "dunya": "DÜNYA", "magazin": "MAGAZİN", "spor": "SPOR"}


@lru_cache(None)
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"Inter-{weight}.otf"), size)


def hex2rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=f) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text: str, weight: str, width: int, max_lines: int, start: int, minimum: int = 34):
    """Metni verilen alana sığacak en büyük punto ile böl."""
    size = start
    while size > minimum:
        f = font(weight, size)
        lines = wrap(draw, text, f, width)
        if len(lines) <= max_lines:
            return f, lines
        size -= 4
    f = font(weight, minimum)
    lines = wrap(draw, text, f, width)[:max_lines]
    return f, lines


def draw_lines(draw, xy, lines, f, fill, spacing: float = 1.18) -> int:
    x, y = xy
    lh = int(f.size * spacing)
    for ln in lines:
        draw.text((x, y), ln, font=f, fill=fill)
        y += lh
    return y


def chip(draw, xy, label: str, color: str, size: int = 30) -> int:
    f = font("Bold", size)
    x, y = xy
    w = draw.textlength(label, font=f)
    pad = size * 0.55
    draw.rounded_rectangle((x, y, x + w + 2 * pad, y + size * 1.7), radius=10, fill=color)
    draw.text((x + pad, y + size * 0.3), label, font=f, fill="#FFFFFF")
    return int(x + w + 2 * pad)


def now_label() -> str:
    return datetime.now(TZ).strftime("%d.%m.%Y • %H:%M")


def base(w: int, h: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (w, h), T["bg"])
    return img, ImageDraw.Draw(img)


def footer(draw, w: int, h: int, sources: str = "") -> None:
    draw.line((70, h - 120, w - 70, h - 120), fill=T["panel"], width=3)
    draw.text((70, h - 95), SETTINGS["account_name"], font=font("Bold", 30), fill=T["text"])
    if sources and SETTINGS.get("show_sources"):
        f = font("Regular", 24)
        txt = f"Kaynak: {sources}"
        while draw.textlength(txt, font=f) > w - 520 and "," in txt:
            txt = txt.rsplit(",", 1)[0] + " +"
        draw.text((w - 70 - draw.textlength(txt, font=f), h - 90), txt, font=f, fill=T["muted"])


# ---------- Karusel (1080x1350) ----------
W, H = 1080, 1350


def carousel(story_id: str, category: str, headline: str, body: str, sources: list[str],
             breaking: bool = True) -> list[str]:
    color = T["category_colors"].get(category, T["accent"])
    src = ", ".join(dict.fromkeys(sources))
    OUT.mkdir(exist_ok=True)
    paths = []

    # 1) Kapak
    img, d = base(W, H)
    d.rectangle((0, 0, W, 14), fill=color)
    x = chip(d, (70, 90), "SON DAKİKA" if breaking else "GÜNDEM", T["accent"]) + 16
    chip(d, (x, 90), CAT_LABEL.get(category, "GÜNDEM"), color)
    d.text((70, 175), now_label(), font=font("SemiBold", 28), fill=T["muted"])
    f, lines = fit_text(d, headline, "Black", W - 140, 7, 92)
    block_h = len(lines) * int(f.size * 1.18)
    draw_lines(d, (70, max(300, (H - block_h) // 2 - 40)), lines, f, T["text"])
    d.text((70, H - 200), "Detaylar için kaydır →", font=font("SemiBold", 30), fill=color)
    footer(d, W, H, src)
    paths.append(str(OUT / f"{story_id}_1.jpg")); img.save(paths[-1], quality=92)

    # 2) Detay
    img, d = base(W, H)
    d.rectangle((0, 0, 14, H), fill=color)
    d.text((70, 90), "NE OLDU?", font=font("Black", 40), fill=color)
    hf, hl = fit_text(d, headline, "Bold", W - 140, 3, 52)
    y = draw_lines(d, (70, 170), hl, hf, T["text"]) + 40
    bf, bl = fit_text(d, body, "Regular", W - 140, 12, 46, 30)
    draw_lines(d, (70, y), bl, bf, T["text"], 1.42)
    footer(d, W, H, src)
    paths.append(str(OUT / f"{story_id}_2.jpg")); img.save(paths[-1], quality=92)
    return paths


def quake_card(qid: str, mag: float, place: str, depth: float, ts: float) -> list[str]:
    color = T["category_colors"]["deprem"]
    img, d = base(W, H)
    d.rectangle((0, 0, W, 14), fill=color)
    chip(d, (70, 90), "DEPREM", color)
    d.text((70, 175), datetime.fromtimestamp(ts, TZ).strftime("%d.%m.%Y • %H:%M:%S"),
           font=font("SemiBold", 30), fill=T["muted"])
    d.text((70, 330), "BÜYÜKLÜK", font=font("Bold", 34), fill=T["muted"])
    d.text((60, 370), f"{mag:.1f}".replace(".", ","), font=font("Black", 300), fill=color)
    pf, pl = fit_text(d, place, "Black", W - 140, 3, 76)
    y = draw_lines(d, (70, 760), pl, pf, T["text"]) + 30
    d.text((70, y), f"Derinlik: {depth:.1f} km".replace(".", ","), font=font("SemiBold", 40), fill=T["text"])
    footer(d, W, H, "AFAD")
    p = str(OUT / f"quake_{qid}.jpg"); img.save(p, quality=92)
    return [p]
