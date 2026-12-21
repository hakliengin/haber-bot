"""Haber kartı için serbest lisanslı fotoğraf (Vikipedi / Wikimedia Commons, ücretsiz, anahtarsız).

Yalnızca kamu malı, CC0, CC BY ve CC BY-SA kabul edilir. Yalnız yüksek çözünürlük (en az 1080 geniş);
açıklamaya fotoğraf bilgisi yazılmaz (kullanıcı 21.12). Bulunamazsa kart düz zeminle hazırlanır."""
from __future__ import annotations

import io
import json
import os
import re
import time

import requests
from PIL import Image

from .core import clean_html

UA = {"User-Agent": "HaberBot/1.0 (RSS news card generator)"}
FREE = re.compile(r"^(cc0|public domain|pd\b|cc by(-sa)? \d)", re.I)
MIN_SIDE = 700
MIN_W = 1080


def _get(url: str, **kw) -> requests.Response:
    for wait in (3, 10, None):
        r = requests.get(url, headers=UA, timeout=25, **kw)
        if r.status_code != 429 or wait is None:
            r.raise_for_status()
            return r
        time.sleep(wait)                                   # Wikimedia hız sınırı
    raise AssertionError


def _search(query: str, limit: int) -> list:
    """Commons dosya araması. Arama motoru yoğunsa HTTP 200 ile hata döner: bekleyip tekrar dener."""
    for wait in (5, 20, None):
        j = _get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "format": "json", "formatversion": 2, "generator": "search",
            "gsrsearch": query, "gsrnamespace": 6, "gsrlimit": limit,
            "prop": "imageinfo", "iiprop": "size"}).json()
        if "error" not in j or wait is None:
            if "error" in j:
                print(f"  ! Commons araması: {j['error'].get('code')}")
            return j.get("query", {}).get("pages", [])
        time.sleep(wait)
    return []


def _query(host: str, **params) -> dict:
    params |= {"action": "query", "format": "json", "formatversion": 2}
    pages = _get(f"https://{host}/w/api.php", params=params).json().get("query", {}).get("pages", [])
    return pages[0] if pages else {}


def find(subject: str | None) -> dict | None:
    """Vikipedi madde adından {'image', 'credit'} döner; uygun fotoğraf yoksa None."""
    subject = (subject or "").strip()
    if not subject:
        return None
    try:
        page = _query("tr.wikipedia.org", titles=subject, redirects=1, prop="pageimages|pageprops",
                      piprop="name", pilicense="free")
        # Anlam ayrımı sayfası yanlış kişiyi getirebilir
        if "disambiguation" in page.get("pageprops", {}):
            return None
        names = [page["pageimage"]] if page.get("pageimage") else []
        # Madde fotoğrafı küçükse Commons'ta aynı konunun büyük fotoğraflarına da bak
        s = _search(f'"{subject}" filetype:bitmap', 15)
        big = sorted((p for p in s if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W),
                     key=lambda p: -p["imageinfo"][0]["width"] * p["imageinfo"][0]["height"])
        # Dosya adı konunun adıyla başlamalı (yoksa başka kişi ya da taraftar fotoğrafı gelebilir)
        names += [t for p in big if (t := p["title"].removeprefix("File:")).casefold().startswith(subject.casefold())]
        return _pick(names)
    except Exception as e:  # noqa: BLE001
        print(f"  ! fotoğraf ({subject}): {type(e).__name__}: {e}")
        return None


SKIP = re.compile(r"logo|map|harita|flag|bayrak|diagram|chart|graph|coat of arms|arma|screenshot|poster", re.I)


def find_scene(keywords: str | None) -> dict | None:
    """Kişi fotoğrafı yoksa konuyu anlatan genel görsel (ör. 'cosmetics shop shelf'): Commons araması."""
    keywords = (keywords or "").strip()
    if not keywords:
        return None
    try:
        s = _search(f"{keywords} filetype:bitmap", 20)
        s.sort(key=lambda p: p.get("index", 0))              # arama sırası = konuya yakınlık
        # Commons araması alakasız sonuç da getirir (kozmetik -> motor fotoğrafı): dosya adında aranan
        # kelimelerden en az biri geçmeli; yanlış görsel, görselsiz karttan kötüdür
        words = [k for k in re.findall(r"\w+", keywords.casefold()) if len(k) >= 4]
        names = [p["title"].removeprefix("File:") for p in s
                 if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W
                 and p["imageinfo"][0].get("height", 0) >= MIN_SIDE and not SKIP.search(p["title"])
                 and any(k[:-1] in p["title"].casefold() for k in words)]
        return _pick(names[:8])
    except Exception as e:  # noqa: BLE001
        print(f"  ! konu görseli ({keywords}): {type(e).__name__}: {e}")
        return None


def find_pixabay(keywords: str | None) -> dict | None:
    """Konu görseli Pixabay'den (ücretsiz, ticari kullanım serbest, kaynak yazmak gerekmez).
    PIXABAY_API_KEY yalnız GitHub Secrets'ta durur; yoksa sessizce atlanır."""
    key, keywords = os.environ.get("PIXABAY_API_KEY"), (keywords or "").strip()
    if not (key and keywords):
        return None
    # Şartlar (pixabay.com/api/docs, 21.12.2026): arama 24 saat önbellekte tutulur; görsel indirilip karta
    # gömülür (Pixabay adresine kalıcı bağlantı yok); dakikada en çok 100 istek; q en çok 100 karakter.
    from .core import db
    q = keywords[:100].lower()
    try:
        row = db().execute("SELECT urls FROM pixabay WHERE q=? AND ts>=?", (q, time.time() - 86400)).fetchone()
        if row:
            urls = json.loads(row[0])
        else:
            r = requests.get("https://pixabay.com/api/", headers=UA, timeout=25, params={
                "key": key, "q": q, "image_type": "photo", "safesearch": "true", "orientation": "horizontal",
                "min_width": MIN_W, "min_height": MIN_SIDE, "per_page": 10, "order": "popular"})
            r.raise_for_status()
            urls = [h["largeImageURL"] for h in r.json().get("hits", [])]   # yatay: 1280 geniş
            db().execute("INSERT OR REPLACE INTO pixabay VALUES(?,?,?)", (q, time.time(), json.dumps(urls))).connection.commit()
        for u in urls[:5]:
            img = Image.open(io.BytesIO(_get(u).content)).convert("RGB")
            if img.width >= MIN_W and min(img.size) >= MIN_SIDE:
                return {"image": img, "credit": ""}
        return None
    except Exception as e:  # noqa: BLE001
        print(f"  ! Pixabay ({keywords}): {type(e).__name__}: {str(e).split('?')[0]}")   # adreste anahtar var
        return None


def for_story(w: dict) -> dict | None:
    """Önce tanınmış kişi/kurum (Wikimedia), olmazsa konu görseli (Pixabay, sonra Wikimedia)."""
    return find(w.get("subject")) or find_pixabay(w.get("scene")) or find_scene(w.get("scene"))


def _pick(names: list[str]) -> dict | None:
    for name in dict.fromkeys(names):
        if not re.search(r"\.jpe?g$", name, re.I):          # logo/harita (svg, png) fotoğraf sayılmaz
            continue
        info = _query("commons.wikimedia.org", titles=f"File:{name}", prop="imageinfo",
                      iiprop="url|extmetadata", iiurlwidth=1920).get("imageinfo", [{}])[0]
        lic = info.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
        if not FREE.match(lic):
            continue
        img = Image.open(io.BytesIO(_get(info.get("thumburl") or info["url"]).content)).convert("RGB")
        if img.width < MIN_W or min(img.size) < MIN_SIDE:   # kart 1080 geniş: daha darı bulanık olur
            continue
        return {"image": img, "credit": ""}
    return None
