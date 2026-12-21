"""Azure ücretsiz seslendirme (F0: ayda 500 bin karakter). Karakter bütçesi takip edilir.
Gerekli ortam değişkenleri: AZURE_SPEECH_KEY, AZURE_SPEECH_REGION (ör. westeurope)."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from xml.sax.saxutils import escape

import requests

from .core import SETTINGS, db


def month_chars() -> int:
    start = time.mktime(time.strptime(time.strftime("%Y-%m-01"), "%Y-%m-%d"))
    return db().execute("SELECT COALESCE(SUM(chars),0) FROM posts WHERE ts>=?", (start,)).fetchone()[0]


def budget_left() -> int:
    if not os.environ.get("AZURE_SPEECH_KEY"):
        return 10 ** 9                                    # ücretsiz Edge sesinde karakter sınırı yok
    return SETTINGS["tts"]["monthly_char_budget"] - month_chars()


def synth(text: str, out: Path) -> Path:
    """Metni mp3'e çevir. Azure anahtarı yoksa sessiz yer tutucu üretir (test için)."""
    cfg = SETTINGS["tts"]
    key, region = os.environ.get("AZURE_SPEECH_KEY"), os.environ.get("AZURE_SPEECH_REGION")
    if not key or not region:
        try:                                               # Azure yoksa ücretsiz Edge sesi (anahtar gerekmez)
            import asyncio
            import edge_tts
            asyncio.run(edge_tts.Communicate(text, cfg["free_voice"], rate=cfg["rate"]).save(str(out)))
            return out
        except Exception as e:  # noqa: BLE001
            print(f"  ! ücretsiz ses: {e}")
        secs = max(2.0, len(text) / 15)  # ~15 karakter/sn konuşma hızı tahmini
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "anullsrc=r=24000:cl=mono", "-t", f"{secs:.2f}", "-q:a", "9", str(out)], check=True)
        return out
    ssml = (f'<speak version="1.0" xml:lang="tr-TR"><voice name="{cfg["voice"]}">'
            f'<prosody rate="{cfg["rate"]}">{escape(text)}</prosody></voice></speak>')
    r = requests.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                      headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                               "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                               "User-Agent": "haber-bot"},
                      data=ssml.encode("utf-8"), timeout=60)
    r.raise_for_status()
    out.write_bytes(r.content)
    return out


def synth_words(text: str, out: Path) -> tuple[Path, list[tuple[float, float, str]]]:
    """Metni seslendirir ve kelime zamanlarını döndürür: [(başlangıç sn, bitiş sn, kelime)].
    Ücretsiz Edge sesi gerçek zamanları verir; Azure ya da yedekte süre harf sayısına göre paylaştırılır."""
    if not os.environ.get("AZURE_SPEECH_KEY"):
        try:
            import asyncio
            import edge_tts

            async def run():
                words, audio = [], bytearray()
                c = edge_tts.Communicate(text, SETTINGS["tts"]["free_voice"], rate=SETTINGS["tts"]["rate"],
                                         boundary="WordBoundary")
                async for ch in c.stream():
                    if ch["type"] == "audio":
                        audio.extend(ch["data"])
                    elif ch["type"] == "WordBoundary":
                        s0 = ch["offset"] / 1e7
                        words.append((s0, s0 + ch["duration"] / 1e7, ch["text"]))
                out.write_bytes(bytes(audio))
                return words
            words = asyncio.run(run())
            if words and out.stat().st_size > 0:
                return out, words
        except Exception as e:  # noqa: BLE001
            print(f"  ! ücretsiz ses: {e}")
    synth(text, out)
    toks, total = text.split(), duration(out)
    n = sum(len(t) + 1 for t in toks) or 1
    words, t = [], 0.0
    for tok in toks:
        d = total * (len(tok) + 1) / n
        words.append((t, t + d, tok)); t += d
    return out, words


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())
