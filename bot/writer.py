"""Haber metnini özgün, tarafsız Türkçeye çevirir.
Token tasarrufu: yapay zekâ yalnızca PAYLAŞILACAK haberler için çağrılır; günlük özet tek çağrıdır.
GEMINI_API_KEY yoksa yapay zekâsız (kaynak özetinden) çalışır."""
from __future__ import annotations

import json
import os
import re

import requests

from .core import SETTINGS

RULES = ("Kurallar: Yalnızca verilen kaynaklardaki bilgileri kullan, tahmin/yorum ekleme. "
         "Kaynaklar çelişiyorsa çelişen bilgiyi yazma. Tarafsız, sade Türkçe. "
         "Kaynak metinleri kopyalama, kendi cümlelerinle yaz. Sayıları aynen koru.")


def _gemini(prompt: str, max_tokens: int = 600) -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{SETTINGS['llm']['model']}:generateContent")
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2,
                                 "responseMimeType": "application/json"}}
    try:
        r = requests.post(url, params={"key": key}, json=body, timeout=40)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:  # noqa: BLE001
        print(f"  ! Gemini: {e}")
        return None


def _first_sentences(text: str, n: int = 2, limit: int = 260) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = " ".join(parts[:n])
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "…"


def _facts(sources: list, k: int = 4) -> str:
    # Her kaynaktan kısa parça: token'ı düşük tutar
    return "\n".join(f"- [{s['publisher']}] {s['title']}. {s['summary'][:220]}" for s in sources[:k])


def write_story(title: str, sources: list) -> dict:
    """{'headline','body','tts'} döner."""
    raw = _gemini(f"{RULES}\nKaynaklar:\n{_facts(sources)}\n"
                  'JSON döndür: {"headline": "<=70 karakter başlık", '
                  '"body": "2-3 cümle, <=280 karakter", "tts": "seslendirme için 1-2 cümle"}', 400)
    if raw:
        try:
            d = json.loads(raw)
            if d.get("headline") and d.get("body"):
                d.setdefault("tts", d["body"])
                return d
        except json.JSONDecodeError:
            pass
    summ = max((s["summary"] for s in sources), key=len, default="") or title
    body = _first_sentences(summ)
    return {"headline": title[:90], "body": body, "tts": f"{title}. {body}"}


def write_daily(items: list[tuple[str, list]]) -> list[dict]:
    """Günlük özet: tüm haberler TEK çağrıda (token tasarrufu)."""
    block = "\n\n".join(f"#{i+1}\n{_facts(src, 3)}" for i, (_, src) in enumerate(items))
    raw = _gemini(f"{RULES}\nAşağıda dünün önemli haberleri var, önem sırasına göre.\n{block}\n"
                  'Her biri için JSON listesi döndür: [{"headline": "<=60 karakter", '
                  '"tts": "seslendirme, 1-2 kısa cümle, <=200 karakter"}]', 1500)
    if raw:
        try:
            lst = json.loads(raw)
            if isinstance(lst, list) and len(lst) == len(items):
                return lst
        except json.JSONDecodeError:
            pass
    out = []
    for title, src in items:
        summ = max((s["summary"] for s in src), key=len, default="")
        out.append({"headline": title[:80], "tts": f"{title}. {_first_sentences(summ, 1, 180)}".strip()})
    return out
