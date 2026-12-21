"""Reels üretimi (1080x1920): Pillow ile kareler + FFmpeg ile birleştirme. Tamamen ücretsiz.
Sade ekran: koyu zemin, büyük başlık, kısa giriş animasyonu (kayma + belirme), alt ilerleme çubuğu."""
from __future__ import annotations

import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from . import tts
from .core import OUT, SETTINGS
from .design import CAT_LABEL, TZ, T, chip, draw_lines, fit_text, font

W, H, FPS = 1080, 1920, 25
PAD = 0.5          # her bölümün sonunda nefes payı (sn)
ANIM = 0.45        # giriş animasyon süresi (sn)


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


SFX_VOL = 0.22     # efektler sesin altında kalsın: duyulur ama rahatsız etmez


def _bg(seg: dict) -> Image.Image | None:
    """Fotoğraflı bölümler için koyulaştırılmış, biraz büyük zemin (yakınlaştırma payı)."""
    ph = seg.get("photo")
    if ph is None:
        return None
    from PIL import ImageOps
    big = ImageOps.fit(ph.convert("RGB"), (int(W * 1.1), int(H * 1.1)), Image.LANCZOS,
                       centering=(0.5, 0.3 if ph.height > ph.width else 0.5))
    mask = Image.new("L", (1, big.height))
    for yy in range(big.height):                          # üst hafif, yazıların olduğu alt kısım koyu
        t = min(1.0, max(0.0, (yy / big.height - 0.25) / 0.45))
        top = max(0.0, 1 - yy / (big.height * 0.18))      # en üstte hesap adı okunsun
        mask.putpixel((0, yy), round(max(110 + 120 * t, 110 + 90 * top)))
    big.paste(Image.new("RGB", big.size, T["bg"]), (0, 0), mask.resize(big.size))
    return big


def _zoom(big: Image.Image, p: float) -> Image.Image:
    """Ken Burns: bölüm boyunca %10 içinden yavaş yakınlaştırma."""
    z = 1.1 - 0.1 * (1 - p)                               # 1.0 -> 1.1 ölçeğinde kırpma
    w, h = int(W * 1.1 / z), int(H * 1.1 / z)
    x, y = (big.width - w) // 2, (big.height - h) // 2
    return big.crop((x, y, x + w, y + h)).resize((W, H), Image.BILINEAR)


def _layers(seg: dict, idx: int, total: int) -> tuple[Image.Image, Image.Image]:
    """Sabit zemin + animasyonlu metin katmanı."""
    color = T["category_colors"].get(seg.get("category", ""), T["text"])
    bg = Image.new("RGB", (W, H), T["bg"])
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.text((80, 130), SETTINGS["account_name"], font=font("Bold", 34), fill=T["muted"])
    if seg["kind"] == "item" and seg.get("num"):
        ld.text((W - 80 - ld.textlength(f"{idx}/{total}", font=font("Bold", 34)), 130),
                f"{idx}/{total}", font=font("Bold", 34), fill=T["muted"])
    if seg["kind"] == "intro":
        ld.rectangle((80, 760, 200, 772), fill=T["accent"])
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 4, 110)
        y = draw_lines(ld, (80, 810), lines, f, T["text"], 1.1) + 30
        ld.text((80, y), seg.get("sub", ""), font=font("SemiBold", 44), fill=T["muted"])
    elif seg["kind"] == "outro":
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 3, 96)
        y = draw_lines(ld, (80, 760), lines, f, T["text"], 1.1) + 30
        ld.text((80, y), seg.get("sub", ""), font=font("SemiBold", 44), fill=T["muted"])
    else:  # item
        if seg.get("num"):
            ld.text((80, 520), f"{seg['num']:02d}", font=font("Black", 200), fill=color)
        chip(ld, (80, 790), CAT_LABEL.get(seg.get("category", ""), "GÜNDEM"), color, 34)
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 4, 92, 52)
        draw_lines(ld, (80, 890), lines, f, T["text"], 1.12)
    return bg, layer


def _caption(words: list, t: float) -> Image.Image | None:
    """Kelime kelime altyazı: 4 kelimelik grup, söylenen kelime beyaz, diğerleri soluk."""
    if not words:
        return None
    i = max((k for k, w in enumerate(words) if w[0] <= t), default=0)
    g0 = i - i % 4
    group = words[g0:g0 + 4]
    f = font("Black", 58)
    img = Image.new("RGBA", (W, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    texts = [w[2] for w in group]
    widths = [d.textlength(x, font=f) for x in texts]
    space = d.textlength(" ", font=f)
    lines, cur, cw = [], [], 0.0                          # gerekirse iki satıra böl
    for k, wd in enumerate(widths):
        if cur and cw + space + wd > W - 160:
            lines.append(cur); cur, cw = [], 0.0
        cw += (space if cur else 0) + wd; cur.append(k)
    lines.append(cur)
    y = 10
    for ln in lines:
        x = 80
        for k in ln:
            d.text((x, y), texts[k], font=f, fill=T["text"] if g0 + k == i else T["muted"])
            x += widths[k] + space
        y += 76
    return img


def _sfx(tmp: Path, starts: list[tuple[float, str]], total: float) -> Path | None:
    """Kendi ürettiğimiz hafif efektler (indirme yok, lisans derdi yok): girişte yumuşak vuruş,
    haber geçişlerinde kısa 'whoosh'. Ses seviyesi düşük tutulur."""
    if not starts:
        return None
    kinds = {
        "boom": "sine=f=55:d=0.7,afade=t=out:st=0.05:d=0.65,volume=1.6",
        "whoosh": "anoisesrc=d=0.45:c=pink:a=0.5,highpass=f=500,lowpass=f=4000,"
                  "afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.25",
    }
    for k, flt in kinds.items():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", flt, "-ar", "44100",
                        "-ac", "1", str(tmp / f"{k}.wav")], check=True)
    args, chains = [], []
    for j, (t0, k) in enumerate(starts):
        args += ["-i", str(tmp / f"{k}.wav")]
        ms = max(0, int(t0 * 1000))
        chains.append(f"[{j}]adelay={ms}|{ms}[s{j}]")
    mix = "".join(f"[s{j}]" for j in range(len(starts)))
    out = tmp / "sfx.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, "-filter_complex",
                    ";".join(chains) + f";{mix}amix=inputs={len(starts)}:normalize=0,"
                    f"apad,atrim=0:{total:.3f},volume={SFX_VOL}", "-ar", "44100", "-ac", "1", str(out)], check=True)
    return out


def render(segments: list[dict], name: str) -> tuple[Path, int]:
    """segments: [{'kind': intro|item|outro, 'title', 'sub', 'tts', 'category', 'num', 'photo'}]
    Döner: (mp4 yolu, harcanan TTS karakteri)."""
    OUT.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="reel_"))
    chars, durs, wavs, words = 0, [], [], []
    for i, s in enumerate(segments):
        mp3, wd = tts.synth_words(s["tts"], tmp / f"a{i}.mp3")
        chars += len(s["tts"])
        dur = tts.duration(mp3) + PAD
        wav = tmp / f"a{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af",
                        f"apad,atrim=0:{dur:.3f}", "-ar", "44100", "-ac", "1", str(wav)], check=True)
        durs.append(dur); wavs.append(wav); words.append(wd)
    (tmp / "list.txt").write_text("".join(f"file '{w.as_posix()}'\n" for w in wavs))
    voice = tmp / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                    str(tmp / "list.txt"), "-c", "copy", str(voice)], check=True)
    total_t = sum(durs)
    starts, t0 = [], 0.0
    for s, dur in zip(segments, durs):
        if s["kind"] == "intro":
            starts.append((t0, "boom"))
        elif s["kind"] == "item":
            starts.append((max(0.0, t0 - 0.15), "whoosh"))
        t0 += dur
    audio = voice
    sfx = _sfx(tmp, starts, total_t)
    if sfx:
        audio = tmp / "audio.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-i", str(sfx), "-filter_complex",
                        "amix=inputs=2:duration=first:normalize=0", "-ar", "44100", str(audio)], check=True)

    out = OUT / f"{name}.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", str(audio), "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
         "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    items = sum(1 for s in segments if s["kind"] == "item")
    elapsed, item_i = 0.0, 0
    for s, dur, wd in zip(segments, durs, words):
        if s["kind"] == "item":
            item_i += 1
        bg, layer = _layers(s, item_i, items)
        big = _bg(s)
        n = int(round(dur * FPS))
        for f in range(n):
            t = f / FPS
            k = _ease(t / ANIM)
            frame = (_zoom(big, f / max(1, n - 1)) if big is not None else bg).convert("RGBA")
            lay = layer
            if k < 1:
                lay = layer.copy()
                lay.putalpha(lay.getchannel("A").point(lambda a, k=k: int(a * k)))
            frame.alpha_composite(lay, (0, int((1 - k) * 60)))
            if s["kind"] == "item":
                cap = _caption(wd, t)
                if cap is not None:
                    frame.alpha_composite(cap, (0, 1400))
            frame = frame.convert("RGB")
            d = ImageDraw.Draw(frame)                     # alt ilerleme çubuğu (tüm video boyunca)
            p = (elapsed + t) / total_t
            d.rectangle((0, H - 14, W, H), fill=T["panel"])
            d.rectangle((0, H - 14, int(W * p), H), fill=T["text"])
            enc.stdin.write(frame.tobytes())
        elapsed += dur
    enc.stdin.close()
    enc.wait()
    if enc.returncode:
        raise RuntimeError("ffmpeg video kodlama hatası")
    return out, chars


def daily_segments(items: list[dict]) -> list[dict]:
    """items önem sırasına göre gelir. Sonuna kadar izletmek için geri sayım: en önemlisi en sonda."""
    day = datetime.now(TZ) - timedelta(days=1)
    months = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
    date = f"{day.day} {months[day.month - 1]} {day.year}"
    hook = next((it.get("hook") for it in items if it.get("hook")), "") or \
        f"Dün {len(items)} önemli gelişme vardı. En önemlisi sonda."
    segs = [{"kind": "intro", "title": "Dün neler oldu?", "sub": date, "tts": hook}]
    n = len(items)
    for i, it in enumerate(reversed(items)):
        rank = n - i                                       # 7, 6, ... 1
        tts = it["tts"] if rank > 1 else f"Ve dünün en önemli gelişmesi. {it['tts']}"
        segs.append({"kind": "item", "num": rank, "title": it["headline"], "category": it.get("category"),
                     "tts": tts, "photo": it.get("photo")})
    segs.append({"kind": "outro", "title": "Yarın sabah yine buradayız",
                 "sub": SETTINGS["account_name"], "tts": "Yarın sabah yine buradayız. Takipte kalın."})
    return segs


def special_segments(headline: str, sentences: list[str], category: str) -> list[dict]:
    """Tek önemli gelişme için 1-2 dakikalık Reels."""
    segs = [{"kind": "item", "title": headline, "category": category, "tts": headline}]
    for s in sentences:
        segs.append({"kind": "item", "title": headline, "sub": s, "category": category, "tts": s})
    segs.append({"kind": "outro", "title": "Gelişmeleri takip etmeye devam edeceğiz",
                 "sub": SETTINGS["account_name"], "tts": "Gelişmeleri takip etmeye devam edeceğiz."})
    return segs
