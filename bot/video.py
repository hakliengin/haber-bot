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


def _layers(seg: dict, idx: int, total: int) -> tuple[Image.Image, Image.Image]:
    """Sabit zemin + animasyonlu metin katmanı."""
    color = T["category_colors"].get(seg.get("category", ""), T["accent"])
    bg = Image.new("RGB", (W, H), T["bg"])
    d = ImageDraw.Draw(bg)
    d.text((80, 130), SETTINGS["account_name"], font=font("Bold", 34), fill=T["muted"])
    if seg["kind"] == "item":
        d.text((W - 80 - d.textlength(f"{idx}/{total}", font=font("Bold", 34)), 130),
               f"{idx}/{total}", font=font("Bold", 34), fill=T["muted"])

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    if seg["kind"] == "intro":
        ld.rectangle((80, 760, 200, 772), fill=T["accent"])
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 4, 110)
        y = draw_lines(ld, (80, 810), lines, f, T["text"], 1.1) + 30
        ld.text((80, y), seg.get("sub", ""), font=font("SemiBold", 44), fill=T["muted"])
    elif seg["kind"] == "outro":
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 3, 96)
        y = draw_lines(ld, (80, 760), lines, f, T["text"], 1.1) + 30
        ld.text((80, y), seg.get("sub", ""), font=font("SemiBold", 44), fill=T["accent"])
    else:  # item
        if seg.get("num"):
            ld.text((80, 560), f"{seg['num']:02d}", font=font("Black", 200), fill=color)
        chip(ld, (80, 810), CAT_LABEL.get(seg.get("category", ""), "GÜNDEM"), color, 34)
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 6, 92, 52)
        y = draw_lines(ld, (80, 910), lines, f, T["text"], 1.12) + 40
        if seg.get("sub"):
            sf, sl = fit_text(ld, seg["sub"], "Regular", W - 160, 6, 44, 34)
            draw_lines(ld, (80, y), sl, sf, T["muted"], 1.35)
    return bg, layer


def render(segments: list[dict], name: str) -> tuple[Path, int]:
    """segments: [{'kind': intro|item|outro, 'title', 'sub', 'tts', 'category', 'num'}]
    Döner: (mp4 yolu, harcanan TTS karakteri)."""
    OUT.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="reel_"))
    chars, durs, wavs = 0, [], []
    for i, s in enumerate(segments):
        mp3 = tts.synth(s["tts"], tmp / f"a{i}.mp3")
        chars += len(s["tts"])
        dur = tts.duration(mp3) + PAD
        wav = tmp / f"a{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af",
                        f"apad,atrim=0:{dur:.3f}", "-ar", "44100", "-ac", "1", str(wav)], check=True)
        durs.append(dur); wavs.append(wav)
    (tmp / "list.txt").write_text("".join(f"file '{w}'\n" for w in wavs))
    audio = tmp / "audio.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                    str(tmp / "list.txt"), "-c", "copy", str(audio)], check=True)

    out = OUT / f"{name}.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", str(audio), "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
         "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    total_t = sum(durs)
    items = sum(1 for s in segments if s["kind"] == "item")
    elapsed, item_i = 0.0, 0
    for s, dur in zip(segments, durs):
        if s["kind"] == "item":
            item_i += 1
        bg, layer = _layers(s, item_i, items)
        n = int(round(dur * FPS))
        static = None
        for f in range(n):
            t = f / FPS
            k = _ease(t / ANIM)
            if k < 1 or static is None:
                frame = bg.copy().convert("RGBA")
                lay = layer if k >= 1 else layer.copy()
                if k < 1:
                    lay.putalpha(lay.getchannel("A").point(lambda a, k=k: int(a * k)))
                frame.alpha_composite(lay, (0, int((1 - k) * 60)))
                frame = frame.convert("RGB")
                if k >= 1:
                    static = frame
            else:
                frame = static.copy()
            # alt ilerleme çubuğu (tüm video boyunca)
            d = ImageDraw.Draw(frame)
            p = (elapsed + t) / total_t
            d.rectangle((0, H - 14, W, H), fill=T["panel"])
            d.rectangle((0, H - 14, int(W * p), H), fill=T["accent"])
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
                     "tts": tts})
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
