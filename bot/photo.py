"""Haber kartı için serbest lisanslı fotoğraf (Vikipedi / Wikimedia Commons, ücretsiz, anahtarsız).

Yalnızca kamu malı, CC0, CC BY ve CC BY-SA kabul edilir. CC BY lisansları fotoğrafçının adını
şart koştuğu için 'credit' gönderi açıklamasına yazılır. Bulunamazsa kart düz zeminle hazırlanır."""
from __future__ import annotations

import io
import re
import time

import requests
from PIL import Image

from .core import clean_html

UA = {"User-Agent": "HaberBot/1.0 (RSS news card generator)"}
FREE = re.compile(r"^(cc0|public domain|pd\b|cc by(-sa)? \d)", re.I)
MIN_SIDE = 500


def _get(url: str, **kw) -> requests.Response:
    for wait in (3, 10, None):
        r = requests.get(url, headers=UA, timeout=25, **kw)
        if r.status_code != 429 or wait is None:
            r.raise_for_status()
            return r
        time.sleep(wait)                                   # Wikimedia hız sınırı
    raise AssertionError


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
        name = page.get("pageimage")
        # Anlam ayrımı sayfası yanlış kişiyi getirebilir; logo/harita (svg, png) fotoğraf sayılmaz
        if not name or "disambiguation" in page.get("pageprops", {}) or not re.search(r"\.jpe?g$", name, re.I):
            return None
        info = _query("commons.wikimedia.org", titles=f"File:{name}", prop="imageinfo",
                      iiprop="url|extmetadata", iiurlwidth=1920).get("imageinfo", [{}])[0]
        meta = info.get("extmetadata", {})
        lic = meta.get("LicenseShortName", {}).get("value", "")
        if not FREE.match(lic):
            return None
        img = Image.open(io.BytesIO(_get(info.get("thumburl") or info["url"]).content)).convert("RGB")
        if min(img.size) < MIN_SIDE:
            return None
        artist = clean_html(meta.get("Artist", {}).get("value", ""))[:80] or "Wikimedia Commons"
        return {"image": img, "credit": f"Fotoğraf: {artist} / {lic}, Wikimedia Commons (kırpıldı)"}
    except Exception as e:  # noqa: BLE001
        print(f"  ! fotoğraf ({subject}): {type(e).__name__}: {e}")
        return None
