"""Tema ve çizim yardımcıları + haber/deprem kartları (Pillow, ücretsiz)."""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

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
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    ink = T["bg"] if r * 0.299 + g * 0.587 + b * 0.114 > 160 else "#FFFFFF"   # açık zeminde koyu yazı
    draw.text((x + pad, y + size * 0.3), label, font=f, fill=ink)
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


# ---------- Haber kartı (1080x1350) ----------
W, H = 1080, 1350


def _paste_photo(img: Image.Image, photo: Image.Image, text_top: int) -> None:
    """Fotoğraf kartın yazı üstündeki bölümünü kaplar; alt kenarı koyu zemine doğru kararır.
    Bölüm yazıya göre ~1080x700-900: yatay fotoğraf yanlardan az kesilir, büyütülüp bulanıklaşmaz."""
    ph_h = max(720, min(H, text_top + 80))
    # Dikey portrelerde yüz üsttedir: kırpmayı yukarıya yakın tut
    ph = ImageOps.fit(photo.convert("RGB"), (W, ph_h), Image.LANCZOS,
                      centering=(0.5, 0.15 if photo.height > photo.width else 0.45))
    img.paste(ph, (0, 0))
    fade0, fade1 = text_top - 420, text_top - 40
    mask = Image.new("L", (1, H))
    for yy in range(H):
        t = min(1.0, max(0.0, (yy - fade0) / (fade1 - fade0)))
        mask.putpixel((0, yy), round(25 + 230 * t * t * (3 - 2 * t)))   # üstte hafif, yazı altında tam zemin (kenar görünmez)
    img.paste(Image.new("RGB", (W, H), T["bg"]), (0, 0), mask.resize((W, H)))


def news_card(story_id: str, category: str, headline: str, body: str, sources: list[str],
              breaking: bool = False, photo: Image.Image | None = None) -> list[str]:
    """Haberin tamamı tek görselde: başlık, hemen altında kısa detay. Fotoğraf varsa üst bölümü kaplar."""
    color = T["accent"] if breaking else T["category_colors"].get(category, T["text"])
    OUT.mkdir(exist_ok=True)
    img, d = base(W, H)
    gap = 80 if photo else 100                             # başlık ile detay arası (çizgi dahil)
    bottom = H - 150                                       # alt bilginin üstü
    max_h = 720 if photo else bottom - 250                 # metnin kaplayabileceği en fazla yükseklik
    hs, bs = (68, 40) if photo else (88, 46)
    while True:                                            # sığana kadar başlık ve detayı birlikte küçült
        hf, hl = fit_text(d, headline, "Black", W - 140, 4 if photo else 5, hs, 40)
        bf, bl = fit_text(d, body, "Regular", W - 140, 9, bs, 30)
        block_h = len(hl) * int(hf.size * 1.18) + gap + len(bl) * int(bf.size * 1.42)
        if block_h <= max_h or (hs <= 40 and bs <= 30):
            break
        hs, bs = max(40, hs - 4), max(30, bs - 2)
    if photo:
        y = bottom - block_h                               # metin alta yaslanır, yüz ve konu üstte kalır
        _paste_photo(img, photo, y)
    else:
        y = 250 + max(0, (bottom - 250 - block_h) // 2)
    if breaking:                                           # şerit yalnız son dakikada (kırmızı); deprem kartı ayrı (sarı)
        d.rectangle((0, 0, W, 14), fill=T["accent"])
        cy = y - 90 if photo else 90
        chip(d, (70, cy), "SON DAKİKA", T["accent"])

    y = draw_lines(d, (70, y), hl, hf, T["text"])
    d.rectangle((70, y + 24, 190, y + 32) if photo else (70, y + 34, 190, y + 42), fill=color)
    draw_lines(d, (70, y + gap), bl, bf, T["text"], 1.42)
    footer(d, W, H, ", ".join(dict.fromkeys(sources)))
    p = str(OUT / f"{story_id}.jpg"); img.save(p, quality=92)
    return [p]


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
