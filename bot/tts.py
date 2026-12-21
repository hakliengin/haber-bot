"""Azure ücretsiz seslendirme (F0: ayda 500 bin karakter). Karakter bütçesi takip edilir.
Gerekli ortam değişkenleri: AZURE_SPEECH_KEY, AZURE_SPEECH_REGION (ör. westeurope)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from array import array
import time
from pathlib import Path
from xml.sax.saxutils import escape

import requests

from .core import SETTINGS, db


def month_chars() -> int:
    start = time.mktime(time.strptime(time.strftime("%Y-%m-01"), "%Y-%m-%d"))
    return db().execute("SELECT COALESCE(SUM(chars),0) FROM posts WHERE ts>=?", (start,)).fetchone()[0]


def ready() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY")) or bool(os.environ.get("AZURE_SPEECH_KEY") and os.environ.get("AZURE_SPEECH_REGION"))


def budget_left() -> int:
    return SETTINGS["tts"]["monthly_char_budget"] - month_chars()


_TTS_MODELS: list[str] | None = None
USED = {"model": None}                                    # deneme komutunda hangi modelin çalıştığını göstermek için


def _gemini_models(key: str) -> list[str]:
    """Hesapta açık olan Gemini ses (TTS) modelleri; ayardaki model öne alınır."""
    global _TTS_MODELS
    if _TTS_MODELS is None:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                         headers={"x-goog-api-key": key}, timeout=30)
        names = [m["name"].split("/")[-1] for m in r.json().get("models", []) if "tts" in m["name"]]
        pref = SETTINGS["tts"].get("gemini_model")
        names.sort(key=lambda n: (n != pref, "pro" in n, "preview" in n, n))  # flash ve kararlı olan önce
        _TTS_MODELS = names
        print(f"  Gemini ses modelleri: {names}")
    return _TTS_MODELS


def _gemini_tts(text: str, out: Path) -> bool:
    """Gemini ile seslendir (aynı GEMINI_API_KEY). Başarısızsa False."""
    import base64
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return False
    cfg = SETTINGS["tts"]
    # Yalnızca okunacak metin gider: talimat eklenirse Gemini onu da sesli okuyor
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": cfg["gemini_voice"]}}}}}
    for attempt in range(2):
        for model in _gemini_models(key):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key}, json=body, timeout=120)
                if r.status_code >= 400:
                    print(f"  ! Gemini ses {model} {r.status_code}: {' '.join(r.text.split())[:160]}")
                    continue
                part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
                raw = base64.b64decode(part["data"])
                if raw[:4] == b"RIFF":                       # başlık ses gibi okunursa "çıt" yapar: at
                    raw = raw[raw.find(b"data") + 8:] if b"data" in raw[:200] else raw[44:]
                rate = int((part.get("mimeType", "").split("rate=") + ["24000"])[1].split(";")[0] or 24000)
                raw = _trim_tail_noise(raw, rate)
                pcm = out.with_suffix(".pcm"); pcm.write_bytes(raw)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1",
                                "-i", str(pcm), "-b:a", "96k", str(out)], check=True)
                USED["model"] = model
                return True
            except Exception as e:  # noqa: BLE001
                print(f"  ! Gemini ses {model}: {type(e).__name__}: {e}")
        time.sleep(20)                                    # hepsi yoğunsa biraz bekleyip bir tur daha
    return False


def synth(text: str, out: Path) -> Path:
    """Metni mp3'e çevir: ayardaki sağlayıcı (azure ya da gemini), olmazsa diğeri, ikisi de yoksa sessiz yer tutucu."""
    cfg = SETTINGS["tts"]
    text = spoken(text)                                # [OpenAI|openeyay] -> seste okunuş
    if cfg.get("provider") == "gemini" and _gemini_tts(text, out):
        return out
    key, region = os.environ.get("AZURE_SPEECH_KEY"), os.environ.get("AZURE_SPEECH_REGION")
    if (not key or not region) and cfg.get("provider") != "gemini" and _gemini_tts(text, out):
        return out                                     # Azure anahtarı yoksa Gemini sesi (21.12)
    if not key or not region:                          # anahtar yoksa sessiz yer tutucu (yalnız deneme)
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


def _trim_tail_noise(raw: bytes, rate: int) -> bytes:
    """Gemini sesinin sonunda ~0,2 sn yüksek, tiz cızırtı geliyor (21.12 videosunda her geçişte ölçüldü:
    konuşmadan ~12 dB yüksek, ~5 kHz). Sondan geriye, cızırtı ya da sessizlik olan 10 ms'lik pencereleri at
    (en çok 0,6 sn), son 30 ms'yi yumuşakça kapat."""
    s = array("h"); s.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        s.byteswap()
    win, end, limit = rate // 100, len(s), max(0, len(s) - int(0.6 * rate))

    def rms(a: int) -> float:
        return (sum(v * v for v in s[a:a + win]) / win) ** 0.5
    levels = sorted(r for r in (rms(a) for a in range(0, len(s) - win, win * 5)) if r > 300)
    loud = 3 * levels[len(levels) // 2] if levels else 1e9    # konuşmanın 3 katı = cızırtı
    for a in range(max(0, len(s) - int(0.4 * rate)), len(s) - win, win):
        if rms(a) > loud:                                  # son 0,4 sn içindeki ilk patlamadan sonrasını at
            end = a
            break
    while end - win > limit:
        w = s[end - win:end]
        r = rms(end - win)
        zcr = sum((w[i] >= 0) != (w[i - 1] >= 0) for i in range(1, win)) / win
        if r < 300 or r > loud or zcr > 0.18:             # sessizlik, aşırı yüksek ya da tiz gürültü: kes
            end -= win
        else:
            break
    s = s[:end]
    f = min(len(s), int(0.03 * rate))
    for i in range(f):
        s[len(s) - f + i] = int(s[len(s) - f + i] * (1 - (i + 1) / f))
    if sys.byteorder == "big":
        s.byteswap()
    return s.tobytes()


_PRON = re.compile(r"\[([^|\]]+)\|([^\]]+)\]")


def spoken(text: str) -> str:
    """Sese gidecek metin: [yazım|okunuş] işaretinden okunuşu alır."""
    return _PRON.sub(lambda m: m.group(2), text)


def shown(text: str) -> str:
    """Ekranda görünecek metin: [yazım|okunuş] işaretinden yazımı alır (altyazıda OpenAI, openeyay değil; 21.12)."""
    return _PRON.sub(lambda m: m.group(1), text)


def synth_words(text: str, out: Path) -> tuple[Path, list[tuple[float, float, str]]]:
    """Metni seslendirir ve kelime zamanlarını döndürür: [(başlangıç sn, bitiş sn, ekranda yazacak kelime)].
    Süre okunuşun harf sayısına göre paylaştırılır; altyazıda kelimenin doğru yazımı görünür."""
    synth(text, out)
    pairs, pos = [], 0                                     # (yazım, okunuş) parçaları
    for m in _PRON.finditer(text):
        pairs += [(w, w) for w in text[pos:m.start()].split()]
        pairs.append((m.group(1), m.group(2))); pos = m.end()
    pairs += [(w, w) for w in text[pos:].split()]
    total = duration(out)
    n = sum(len(s) + 1 for _, s in pairs) or 1
    words, t = [], 0.0
    for show, say in pairs:
        d = total * (len(say) + 1) / n
        words.append((t, t + d, show)); t += d
    return out, words


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())
