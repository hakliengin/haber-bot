"""Haber kartı için serbest lisanslı fotoğraf (Vikipedi / Wikimedia Commons, ücretsiz, anahtarsız).

Yalnızca kamu malı, CC0, CC BY ve CC BY-SA kabul edilir. Yalnız yüksek çözünürlük (en az 1080 geniş).
CC BY / BY-SA fotoğrafta fotoğrafçı adı ve lisans açıklamanın EN SONUNA yazılır (lisans şartı; kullanıcı 21.12:
link yok, açıklamaya). Pixabay ve kamu malında yazılmaz. Bulunamazsa kart düz zeminle hazırlanır."""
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


def _person_names(subject: str) -> list[str]:
    """Kişi/kurum: Vikipedi madde fotoğrafı + Commons'ta adıyla başlayan büyük fotoğraflar."""
    page = _query("tr.wikipedia.org", titles=subject, redirects=1, prop="pageimages|pageprops",
                  piprop="name", pilicense="free")
    if "disambiguation" in page.get("pageprops", {}):      # anlam ayrımı yanlış kişiyi getirebilir
        return []
    names = [page["pageimage"]] if page.get("pageimage") else []
    s = _search(f'"{subject}" filetype:bitmap', 15)
    big = sorted((p for p in s if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W),
                 key=lambda p: -p["imageinfo"][0]["width"] * p["imageinfo"][0]["height"])
    # Dosya adı konunun adıyla başlamalı (yoksa başka kişi ya da taraftar fotoğrafı gelebilir)
    names += [t for p in big if (t := p["title"].removeprefix("File:")).casefold().startswith(subject.casefold())]
    return names


SKIP = re.compile(r"logo|map|harita|flag|bayrak|diagram|chart|graph|coat of arms|arma|screenshot|poster", re.I)
# Çizim, çizgi film, 3D/yapay zekâ görseli haber kartına konmaz (kullanıcı 21.12: "çocukça" görseller)
DRAWN = re.compile(r"cartoon|illustrat|drawing|clip ?art|vector|render|\b3d\b|ai[- ]generated|anime|comic|"
                   r"character|figure|figurine|doll|toy|lego|emoji|\bicon\b|sketch|mascot|karikat|çizim|çizgi", re.I)



def _scene_names(keywords: str) -> list[str]:
    """Konu görseli için Commons araması (ör. 'ambulance')."""
    s = _search(f"{keywords} filetype:bitmap", 20)
    s.sort(key=lambda p: p.get("index", 0))                  # arama sırası = konuya yakınlık
    # Commons araması alakasız sonuç da getirir (kozmetik -> motor fotoğrafı): dosya adında aranan
    # kelimelerden en az biri geçmeli; yanlış görsel, görselsiz karttan kötüdür
    words = [k for k in re.findall(r"\w+", keywords.casefold()) if len(k) >= 4]
    return [p["title"].removeprefix("File:") for p in s
            if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W
            and p["imageinfo"][0].get("height", 0) >= MIN_SIDE and not SKIP.search(p["title"])
            and not DRAWN.search(p["title"])
            and any(k[:-1] in p["title"].casefold() for k in words)][:8]


def _pixabay_urls(keywords: str) -> list[str]:
    """Pixabay araması (ücretsiz, ticari kullanım serbest, kaynak yazmak gerekmez).
    Şartlar (pixabay.com/api/docs, 21.12.2026): arama 24 saat önbellekte tutulur; görsel indirilip karta
    gömülür (Pixabay adresine kalıcı bağlantı yok); dakikada en çok 100 istek; q en çok 100 karakter.
    PIXABAY_API_KEY yalnız GitHub Secrets'ta durur; yoksa atlanır."""
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    from .core import db
    q = keywords[:100].lower()
    row = db().execute("SELECT urls FROM pixabay WHERE q=? AND ts>=?", (q, time.time() - 86400)).fetchone()
    if row:
        return json.loads(row[0])
    try:
        r = requests.get("https://pixabay.com/api/", headers=UA, timeout=25, params={
            "key": key, "q": q, "image_type": "photo", "safesearch": "true", "orientation": "horizontal",
            "min_width": MIN_W, "min_height": MIN_SIDE, "per_page": 10, "order": "popular"})
        r.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(str(e).split("?")[0]) from None   # hata adresinde anahtar var: yazdırma
    urls = [h["largeImageURL"] for h in r.json().get("hits", [])      # yatay: 1280 geniş
            if not DRAWN.search(h.get("tags", ""))]
    db().execute("INSERT OR REPLACE INTO pixabay VALUES(?,?,?)", (q, time.time(), json.dumps(urls))).connection.commit()
    return urls


def _good(img: Image.Image) -> bool:
    return img.width >= MIN_W and min(img.size) >= MIN_SIDE  # kart 1080 geniş: daha darı bulanık olur


def _credit(meta: dict, lic: str, name: str) -> str:
    """CC BY / CC BY-SA fotoğrafçının adının yazılmasını şart koşar; kamu malı ve CC0'da gerek yok.
    Ad yoksa (ör. kırpılmış kopya) dosyanın Commons adı yazılır: bulunabilsin."""
    if re.match(r"(cc0|public domain|pd\b)", lic, re.I):
        return ""
    who = ""
    for k in ("Attribution", "Artist"):
        who = clean_html(meta.get(k, {}).get("value", "")).strip()
        if who:
            break
    if not who:
        who = "dosya " + re.sub(r"\.jpe?g$", "", name, flags=re.I).replace("_", " ")
    return f"📷 Fotoğraf: {who[:80]} / Wikimedia Commons ({lic})"


def _commons_images(names: list[str]):
    """(görsel, kaynak satırı) üretir."""
    for name in dict.fromkeys(names):
        if not re.search(r"\.jpe?g$", name, re.I):          # logo/harita (svg, png) fotoğraf sayılmaz
            continue
        try:
            info = _query("commons.wikimedia.org", titles=f"File:{name}", prop="imageinfo",
                          iiprop="url|extmetadata", iiurlwidth=1920).get("imageinfo", [{}])[0]
            meta = info.get("extmetadata", {})
            lic = meta.get("LicenseShortName", {}).get("value", "")
            if not FREE.match(lic):
                continue
            img = Image.open(io.BytesIO(_get(info.get("thumburl") or info["url"]).content)).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! fotoğraf ({name}): {type(e).__name__}")
            continue
        if _good(img):
            yield img, _credit(meta, lic, name)


def _url_images(urls: list[str]):
    for u in urls[:6]:
        try:
            img = Image.open(io.BytesIO(_get(u).content)).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! görsel indirilemedi: {type(e).__name__}")
            continue
        if _good(img):
            yield img, ""                                     # Pixabay: kaynak yazmak gerekmez


def candidates(w: dict):
    """Sırayla aday fotoğraflar: tanınmış kişi/kurum (Wikimedia) -> konu görseli (Pixabay -> Wikimedia).
    Telegram'da "Fotoğrafı değiştir" her basışta bir sonrakine geçer."""
    subject, scene = (w.get("subject") or "").strip(), (w.get("scene") or "").strip()
    steps = [("kişi", lambda: _commons_images(_person_names(subject)) if subject else ()),
             ("Pixabay", lambda: _url_images(_pixabay_urls(scene)) if scene else ()),
             ("konu", lambda: _commons_images(_scene_names(scene)) if scene else ())]
    for label, make in steps:
        try:
            yield from make()
        except Exception as e:  # noqa: BLE001
            print(f"  ! fotoğraf araması ({label}): {type(e).__name__}: {e}")


def for_story(w: dict, skip: int = 0) -> dict | None:
    """skip: kaç aday atlanacak (kullanıcı fotoğrafı beğenmediyse). Aday kalmazsa None: fotoğrafsız kart."""
    for i, (img, credit) in enumerate(candidates(w)):
        if i >= skip:
            return {"image": img, "credit": credit}
    return None


def find(subject: str | None) -> dict | None:
    """Vikipedi madde adından {'image', 'credit'} (deneme ve eski çağrılar için)."""
    return for_story({"subject": subject})


def find_scene(keywords: str | None) -> dict | None:
    for img, credit in _commons_images(_scene_names((keywords or "").strip())) if keywords else ():
        return {"image": img, "credit": credit}
    return None
