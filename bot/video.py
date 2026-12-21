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


SFX_VOL = 0.18     # efektler sesin altında kalsın: duyulur ama rahatsız etmez
LEAD = 0.9         # videonun başında, ses başlamadan önceki sessizlik (ilk kelime yutulmasın)
FADE = 0.03        # her ses parçasının başına/sonuna çok kısa geçiş: "çıt" sesi olmasın


PH = 960           # fotoğraf üst yarıda (kullanıcı 21.12: alt taraf koyu kalsın, yazı okunsun)


def _bg(seg: dict) -> Image.Image | None:
    """Fotoğraf ekranın üst ~%44'ünde; alta doğru yumuşakça koyu zemine karışır. Başlık ve altyazı
    düz koyu zeminde kalır. Zemin biraz büyük çizilir (yakınlaştırma payı)."""
    ph = seg.get("photo")
    if ph is None:
        return None
    from PIL import ImageOps
    bw, bh = int(W * 1.1), int(H * 1.1)
    off = (bh - H) // 2                                   # yakınlaştırma ortadan kırpar: üst pay
    ph_h = PH + off
    big = Image.new("RGB", (bw, bh), T["bg"])
    big.paste(ImageOps.fit(ph.convert("RGB"), (bw, ph_h), Image.LANCZOS,
                           centering=(0.5, 0.25 if ph.height > ph.width else 0.4)), (0, 0))
    mask = Image.new("L", (1, bh))
    f0, f1 = off + 330, off + PH                          # kartlardaki gibi uzun, yumuşak geçiş (kullanıcı 21.12)
    for yy in range(bh):
        t = min(1.0, max(0.0, (yy - f0) / (f1 - f0)))
        top = max(0.0, 1 - (yy - off) / 260)              # en üstte hesap adı okunsun
        mask.putpixel((0, yy), round(max(40 + 215 * t * t * (3 - 2 * t), 40 + 120 * top)))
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
        top = f"{seg['date']}  ·  {idx}/{total}" if seg.get("date") else f"{idx}/{total}"   # hangi gün olduğu belli olsun
        ld.text((W - 80 - ld.textlength(top, font=font("Bold", 34)), 130), top, font=font("Bold", 34), fill=T["muted"])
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
        # Fotoğraf üstte (0-840); numara, etiket ve başlık altındaki koyu zeminde
        if seg.get("num"):
            n = f"{seg['num']:02d}"
            ld.text((W - 80 - ld.textlength(n, font=font("Black", 110)), 850), n, font=font("Black", 110), fill=color)
        chip(ld, (80, 885), CAT_LABEL.get(seg.get("category", ""), "GÜNDEM"), color, 34)
        f, lines = fit_text(ld, seg["title"], "Black", W - 160, 4, 84, 50)
        draw_lines(ld, (80, 985), lines, f, T["text"], 1.12)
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
    """Kendi ürettiğimiz hafif efektler (indirme yok, lisans derdi yok). Sert vuruş ya da cızırtılı gürültü
    YOK (kullanıcı istemiyor): girişte yumuşak 'pop', haber geçişlerinde boğuk, hava gibi kısa 'whoosh'."""
    if not starts:
        return None
    kinds = {
        # Yumuşak whoosh: kahverengi gürültü, tiz kesik, yuvarlak giriş/çıkış (eski pembe gürültü cızırtı gibiydi)
        "whoosh": "anoisesrc=d=0.5:c=brown:a=0.9,lowpass=f=1400,highpass=f=120,"
                  "afade=t=in:d=0.3:curve=qsin,afade=t=out:st=0.3:d=0.2:curve=qsin,volume=1.4",
        # Pop: perdesi hızla düşen kısa ton (baloncuk sesi)
        "pop": "aevalsrc='0.8*sin(2*PI*(300+700*exp(-t*40))*t)*exp(-t*30)':d=0.15:s=44100",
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
        speech = tts.duration(mp3)
        lead = LEAD if i == 0 else 0.0
        dur = lead + speech + PAD
        wd = [(a + lead, b + lead, w) for a, b, w in wd]
        ms = int(lead * 1000)
        wav = tmp / f"a{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af",
                        f"afade=t=in:d={FADE},afade=t=out:st={max(0.0, speech - FADE):.3f}:d={FADE},"
                        f"adelay={ms}|{ms},apad,atrim=0:{dur:.3f}", "-ar", "44100", "-ac", "1", str(wav)],
                       check=True)
        durs.append(dur); wavs.append(wav); words.append(wd)
    (tmp / "list.txt").write_text("".join(f"file '{w.as_posix()}'\n" for w in wavs))
    voice = tmp / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                    str(tmp / "list.txt"), "-c", "copy", str(voice)], check=True)
    total_t = sum(durs)
    starts, t0 = [], 0.0
    for s, dur in zip(segments, durs):
        if s["kind"] == "intro":
            starts.append((t0 + LEAD - 0.25, "pop"))
        elif s["kind"] == "item":
            starts.append((max(0.0, t0 - 0.45), "whoosh"))
            starts.append((t0, "pop"))
        t0 += dur
    clean = tmp / "voice_clean.wav"                     # taşma (cızırtı) olmasın: biraz kıs + sınırla
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-af",
                    "adeclick,adeclip,volume=0.85,alimiter=limit=0.9", "-ar", "44100", "-ac", "1", str(clean)], check=True)
    audio = clean
    sfx = _sfx(tmp, starts, total_t) if SETTINGS.get("video", {}).get("sfx", False) else None
    if sfx:
        audio = tmp / "audio.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clean), "-i", str(sfx), "-filter_complex",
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
    """Sade gündem özeti: önem sırasıyla, gösteriş ve merak cümlesi yok. Haber sayısı güne göre değişir."""
    day = datetime.now(TZ)                                  # gün sonu özeti (akşam): bugün
    months = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
    date = f"{day.day} {months[day.month - 1]} {day.year}"
    segs = [{"kind": "intro", "title": "Bugün neler oldu?", "sub": date,
             "tts": f"{date}. İşte günün özeti."}]
    for i, it in enumerate(items, 1):
        segs.append({"kind": "item", "num": i, "title": it["headline"], "category": it.get("category"),
                     "tts": it["tts"], "photo": it.get("photo"), "date": date})
    segs.append({"kind": "outro", "title": "Günün özeti bu kadar",
                 "sub": SETTINGS["account_name"],
                 "tts": "Günün özeti bu kadar. Yarın akşam yine buradayız, takipte kal."})
    return segs


def special_segments(headline: str, sentences: list[str], category: str) -> list[dict]:
    """Tek önemli gelişme için 1-2 dakikalık Reels."""
    segs = [{"kind": "item", "title": headline, "category": category, "tts": headline}]
    for s in sentences:
        segs.append({"kind": "item", "title": headline, "sub": s, "category": category, "tts": s})
    segs.append({"kind": "outro", "title": "Gelişmeleri takip etmeye devam edeceğiz",
                 "sub": SETTINGS["account_name"], "tts": "Gelişmeleri takip etmeye devam edeceğiz."})
    return segs
