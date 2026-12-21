"""Tema ve çizim yardımcıları + haber/deprem kartları (Pillow, ücretsiz)."""
from __future__ import annotations

import re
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


def draw_lines(draw, xy, lines, f, fill, spacing: float = 1.18, shadow: bool = False) -> int:
    x, y = xy
    lh = int(f.size * spacing)
    for ln in lines:
        if shadow:                                         # fotoğraf üstünde okunsun diye koyu gölge ve kontur
            draw.text((x + 3, y + 3), ln, font=f, fill=T["bg"])
            draw.text((x, y), ln, font=f, fill=fill, stroke_width=2, stroke_fill=T["bg"])
        else:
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


def _face(photo: Image.Image):
    """En büyük yüzün kutusu (x, y, w, h) ya da None. OpenCV'nin hazır yüz modeli, internet gerekmez."""
    try:
        import cv2
        import numpy as np
        small = photo.convert("L"); k = 900 / max(small.size)
        if k < 1:
            small = small.resize((round(small.width * k), round(small.height * k)))
        else:
            k = 1
        det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = det.detectMultiScale(np.asarray(small), scaleFactor=1.1, minNeighbors=6,
                                     minSize=(max(30, small.width // 20),) * 2)
    except Exception:  # noqa: BLE001
        return None
    if len(faces) == 0:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return x / k, y / k, w / k, h / k


def _crop(photo: Image.Image, ph_h: int, visible: int) -> Image.Image:
    """Fotoğrafı W x ph_h boyutuna kırpar. Yüz varsa kafanın tamamı ve üstünde boşluk kalır,
    yüz yazının üstündeki görünür bölgeye (0..visible) oturur."""
    photo = photo.convert("RGB")
    s = max(W / photo.width, ph_h / photo.height)
    sw, sh = round(photo.width * s), round(photo.height * s)
    big = photo.resize((sw, sh), Image.LANCZOS)
    f = _face(photo)
    if f:
        fx, fy, fw, fh = (v * s for v in f)
        left = fx + fw / 2 - W / 2
        top = fy + fh / 2 - visible * 0.42                 # yüz merkezi görünür bölgenin ~%42'sinde
        top = min(top, fy - fh * 0.55)                     # saç ve alın kesilmesin
    else:                                                  # yüz yoksa: dikeyde üst, yatayda üst-orta
        left = (sw - W) / 2
        top = (sh - ph_h) * (0.1 if photo.height > photo.width else 0.3)
    left = round(min(max(0, left), sw - W)); top = round(min(max(0, top), sh - ph_h))
    return big.crop((left, top, left + W, top + ph_h))


def _full_photo(img: Image.Image, photo: Image.Image) -> None:
    """İkinci sayfa: fotoğraf tam boy; yalnız en altta imza okunsun diye kısa, yumuşak bir gölge."""
    img.paste(_crop(photo, H, H - 200), (0, 0))
    fade0, full = H - 330, H - 120
    mask = Image.new("L", (1, H))
    for yy in range(H):
        t = min(1.0, max(0.0, (yy - fade0) / (full - fade0)))
        mask.putpixel((0, yy), round(230 * t * t * (3 - 2 * t)))
    img.paste(Image.new("RGB", (W, H), T["bg"]), (0, 0), mask.resize((W, H)))


def _paste_photo(img: Image.Image, photo: Image.Image, text_top: int) -> None:
    """Fotoğraf kartın üst dörtte üçünü kaplar (kullanıcı 21.12: fotoğraf az görünüyordu)."""
    ph_h = min(H, max(round(H * 0.75), text_top + 80))   # fotoğraf koyu zeminin tam olduğu yere kadar iner
    img.paste(_crop(photo, ph_h, text_top - 120), (0, 0))
    # Koyu zemin yalnız alt çeyrekte tam (kullanıcı 21.12). Yukarı doğru uzun ve yumuşak bir renk
    # geçişiyle şeffaflaşır: çizgi ya da ani açılma yok. Yazı uzunluğundan bağımsız (kullanıcı 21.12).
    full = round(H * 0.75)
    fade0 = round(H * 0.4)                             # her fotoğraflı kartta aynı: üst %40 tamamen açık
    mask = Image.new("L", (1, H))
    for yy in range(H):
        t = min(1.0, max(0.0, (yy - fade0) / (full - fade0)))
        mask.putpixel((0, yy), round(255 * t * t * (3 - 2 * t)))
    img.paste(Image.new("RGB", (W, H), T["bg"]), (0, 0), mask.resize((W, H)))


def _sentences(text: str, n: int, limit: int) -> str:
    """İlk n cümle, en çok limit karakter (cümle ortasından kesmez)."""
    parts = re.split(r"(?<=[.!?])\s+", " ".join(str(text).split()))
    out = ""
    for s in parts[:n]:
        if out and len(out) + 1 + len(s) > limit:
            break
        out = f"{out} {s}".strip()
    return out or str(text)[:limit]


def news_card(story_id: str, category: str, headline: str, body: str, sources: list[str],
              breaking: bool = False, photo: Image.Image | None = None,
              photo2: Image.Image | None = None, detail: str = "") -> list[str]:
    """Tek sayfa: başlık + kısa detay. İki fotoğraf varsa kaydırmalı: 1. sayfa büyük başlık + tek cümle,
    2. sayfa rakamlar ve ayrıntı (kullanıcı 21.12: detay açıklamaya kalmasın, görselden okunsun)."""
    two = bool(photo and photo2 and detail)
    if two:
        body = _sentences(body, 1, 130)
    color = T["accent"] if breaking else T["category_colors"].get(category, T["text"])
    OUT.mkdir(exist_ok=True)
    img, d = base(W, H)
    gap = 80 if photo else 100                             # başlık ile detay arası (çizgi dahil)
    bottom = H - 150                                       # alt bilginin üstü
    max_h = 600 if photo else bottom - 250                 # metnin kaplayabileceği en fazla yükseklik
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

    y = draw_lines(d, (70, y), hl, hf, T["text"], shadow=bool(photo))
    d.rectangle((70, y + 24, 190, y + 32) if photo else (70, y + 34, 190, y + 42), fill=color)
    draw_lines(d, (70, y + gap), bl, bf, T["text"], 1.42, shadow=bool(photo))
    footer(d, W, H, ", ".join(dict.fromkeys(sources)))
    p = str(OUT / f"{story_id}.jpg"); img.save(p, quality=92)
    if not two:
        return [p]
    img2, d2 = base(W, H)                                  # ikinci sayfa: ikinci fotoğraf + ayrıntı yazısı
    text = _sentences(detail, 5, 520)
    fs = 46
    while True:
        df, dl = fit_text(d2, text, "Regular", W - 140, 14, fs, 30)
        block_h = len(dl) * int(df.size * 1.42)
        if block_h <= 760 or fs <= 30:
            break
        fs -= 2
    y = bottom - block_h
    _paste_photo(img2, photo2, y - 60)
    d2.rectangle((70, y - 40, 190, y - 32), fill=color)
    draw_lines(d2, (70, y), dl, df, T["text"], 1.42, shadow=True)
    footer(d2, W, H, ", ".join(dict.fromkeys(sources)))
    p2 = str(OUT / f"{story_id}_2.jpg"); img2.save(p2, quality=92)
    return [p, p2]


def quake_card(qid: str, mag: float, place: str, depth: float, ts: float) -> list[str]:
    color = T["category_colors"]["deprem"]
    OUT.mkdir(exist_ok=True)                               # GitHub'da out/ yok (21.12: Van 5,4 bu yüzden paylaşılamadı)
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
