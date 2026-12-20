"""Haber metnini özgün, tarafsız Türkçeye çevirir.
Token tasarrufu: yapay zekâ yalnızca PAYLAŞILACAK haberler için çağrılır; günlük özet tek çağrıdır.
GEMINI_API_KEY yoksa yapay zekâsız (kaynak özetinden) çalışır."""
from __future__ import annotations

import json
import os
import re
import time

import requests

from .core import SETTINGS

RULES = ("Kurallar: Yalnızca verilen kaynaklardaki bilgileri kullan, tahmin/yorum ekleme. "
         "Kaynaklar çelişiyorsa çelişen bilgiyi yazma. Tarafsız, sade Türkçe. "
         "Kaynak metinleri kopyalama, kendi cümlelerinle yaz. Sayıları aynen koru. "
         "Tarafsızlık: iktidara da muhalefete de, hiçbir parti, kişi ya da ülkeye yakın ya da karşı görünme. "
         "Öven, yeren, alay eden ya da duygu yükleyen sıfat kullanma ('tarihi', 'skandal', 'müjde', 'hezimet'). "
         "Kaynağın taraflı ifadesini alma, yalnızca olanı yaz. İddia ve görüşü gerçek gibi verme, kimin "
         "söylediğini belirt. Tartışmalı konuda kaynaklarda varsa iki tarafın görüşünü de eşit ağırlıkta yaz. "
         "Yargı kararı yoksa kimseyi suçlu gösterme.")


WORTH = ("worth: 1-10 arası haber değeri puanı; 7 ve üstü paylaşılır. "
         "Ana ölçüt: Türkiye'de yaşayan insanların genelini ilgilendiriyor mu? Ne kadar çok kişiyi ilgilendiriyorsa puan o kadar yüksek. "
         "Şehit haberi ve milli konular (ordu, güvenlik, sınır, milli yas): her zaman 9-10. "
         "Büyük afet, çok ölümlü kaza, yeni yasa/karar, ekonomi kararı, büyük uluslararası gelişme: 8-10. "
         "Türkiye'nin çıkarını etkileyen dış gelişme (imzalanan, biten ya da bozulan anlaşma, yaptırım, "
         "gümrük/vize kararı, Türkiye'nin dışında bırakıldığı toplantı ya da ittifak): 8-10. "
         "Ölümlü kaza ve yangın, ülkede konuşulan ya da sıra dışı cinayet, önemli operasyon, son dakika "
         "gelişmesi: 7-8. "
         "Ölüm ya da ağır sonuç içermeyen sıradan olay (araç yangını, trafik yoğunluğu, küçük kavga), günlük "
         "hava durumu, tek ilçeyi ilgilendiren idari duyuru, siyasetçiler arası laf dalaşı, nezaket görüşmesi, "
         "magazin, tanıtım ve 'uzmanı uyardı' haberi: 1-4. "
         "Kendine sor: takipçi bunu görünce 'ne alaka, bunu niye paylaştınız' der mi? Derse en fazla 4 ver.")

STYLE = ("Başlık haberin özünü tek başına anlatsın: kim, ne yaptı, varsa en önemli sayı ve yer. "
         "Merak uyandırıp bilgiyi saklama, ünlem ve 'flaş/şok' kullanma. Detay başlığı tekrar etmesin, "
         "yeni bilgi eklesin; 'kamuoyuna duyuruldu' gibi boş cümle yazma.")


def _gemini(prompt: str, max_tokens: int = 600) -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    body = {"contents": [{"parts": [{"text": prompt}]}],
            # Sınır, modelin düşünme token'larını da kapsar; cevap yarıda kesilmesin diye pay bırakılır
            "generationConfig": {"maxOutputTokens": max_tokens + 3000,
                                 "responseMimeType": "application/json"}}
    try:
        # Anahtar adreste değil başlıkta: hata mesajlarına ve kayıtlara düşmesin
        # Ücretsiz modeller bazen yoğun olur (503): sıradaki modele geç, hepsi yoğunsa bekleyip bir tur daha dene
        models = [SETTINGS["llm"]["model"], *SETTINGS["llm"].get("fallback_models", [])]
        r = None
        for i, model in enumerate(models * 2):
            if i == len(models):
                time.sleep(15)
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=40)
            if r.status_code < 400:
                break
            print(f"  ! Gemini {model} {r.status_code}: {' '.join(r.text.split())[:160]}")
        if r.status_code >= 400:
            return None
        cand = r.json()["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
        if not text:
            print(f"  ! Gemini boş cevap verdi ({cand.get('finishReason')})")
        return text or None
    except Exception as e:  # noqa: BLE001
        print(f"  ! Gemini: {type(e).__name__}: {e}")
        return None


def _first_sentences(text: str, n: int = 2, limit: int = 260) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = " ".join(parts[:n])
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "…"


def _facts(sources: list, k: int = 4, chars: int = 220) -> str:
    # Her kaynaktan kısa parça: token'ı düşük tutar
    return "\n".join(f"- [{s['publisher']}] {s['title']}. {s['summary'][:chars]}" for s in sources[:k])


def write_story(title: str, sources: list) -> dict:
    """{'headline','body','tts','worth'} döner. worth: 1-10 (yapay zekâ yoksa None)."""
    raw = _gemini(f"{RULES}\n{WORTH}\n{STYLE}\nKaynaklar:\n{_facts(sources, 5, 500)}\n"
                  'JSON döndür: {"worth": 1-10, "headline": "<=70 karakter başlık", '
                  '"body": "görselde yazacak 1-2 kısa cümle, <=170 karakter", '
                  '"detail": "gönderi açıklaması: ne oldu, öncesi, sonrası, kimi nasıl etkiliyor; 5-10 cümle. Kaynaklarda bilgi azsa kısa tut, uydurma", '
                  '"tts": "seslendirme için 1-2 cümle", '
                  '"subject": "fotoğraf için haberin ana konusu: tanınmış kişi, kurum ya da yerin Türkçe '
                  'Vikipedi madde adı. Sıradan vatandaş, mağdur ya da şüpheli yazma; can kaybı, kaza ve afet haberinde '
                  'yer adı yazma; emin değilsen boş bırak"}', 1200)
    if raw:
        try:
            # Model bazen JSON'u listeye ya da ``` içine koyar, bazen sonuna fazladan metin ekler
            d = json.JSONDecoder().raw_decode(raw[re.search(r"[\[{]", raw).start():])[0]
            d = d[0] if isinstance(d, list) else d
            d["worth"] = int(float(d["worth"]))
            if not (d.get("headline") and d.get("body")):
                d["worth"] = min(d["worth"], 1)            # metin yazmadıysa paylaşılamaz
                d["headline"], d["body"] = d.get("headline") or title, d.get("body") or title
            d["tts"] = d.get("tts") or d["body"]
            d["detail"] = str(d.get("detail") or d["body"])[:1800]   # Instagram açıklama sınırı 2200 karakter
            d["body"] = _first_sentences(d["body"], 2, 220)   # tek görsele sığsın
            return d
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as e:
            print(f"  ! Gemini cevabı okunamadı ({type(e).__name__}): {raw[:300]!r}")
    summ = max((s["summary"] for s in sources), key=len, default="") or title
    body = _first_sentences(summ)
    return {"headline": title[:90], "body": body, "detail": body, "tts": f"{title}. {body}", "worth": None}


def write_daily(items: list[tuple[str, list]]) -> list[dict]:
    """Günlük özet: tüm haberler TEK çağrıda (token tasarrufu)."""
    block = "\n\n".join(f"#{i+1}\n{_facts(src, 3)}" for i, (_, src) in enumerate(items))
    raw = _gemini(f"{RULES}\n{WORTH}\nAşağıda dünün aday haberleri var.\n{block}\n"
                  'Her biri için sırayla JSON listesi döndür: [{"i": numara, "worth": 1-10, '
                  '"headline": "<=60 karakter", "tts": "seslendirme, 1-2 kısa cümle, <=200 karakter"}]', 1800)
    if raw:
        try:
            lst = json.loads(raw)
            if isinstance(lst, list) and len(lst) == len(items):
                for d in lst:
                    d["worth"] = int(d.get("worth") or 0)
                return lst
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
    out = []
    for title, src in items:
        summ = max((s["summary"] for s in src), key=len, default="")
        out.append({"headline": title[:80], "tts": f"{title}. {_first_sentences(summ, 1, 180)}".strip(),
                    "worth": None})
    return out
