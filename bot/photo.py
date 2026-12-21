"""Haber kartı için serbest lisanslı fotoğraf (Vikipedi / Wikimedia Commons, ücretsiz, anahtarsız).

Yalnızca kamu malı, CC0, CC BY ve CC BY-SA kabul edilir. Yalnız yüksek çözünürlük (en az 1080 geniş).
CC BY / BY-SA fotoğrafta fotoğrafçı adı ve lisans açıklamanın EN SONUNA yazılır (lisans şartı; kullanıcı 21.12:
link yok, açıklamaya). Pixabay ve kamu malında yazılmaz. Bulunamazsa kart düz zeminle hazırlanır."""
from __future__ import annotations

import html
import io
import json
import os
import re
import time

import requests
from urllib.parse import urljoin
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
            "prop": "imageinfo|categories", "iiprop": "size", "clshow": "!hidden", "cllimit": "max"}).json()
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
    s = _search(f'"{subject}"', 15)
    big = sorted((p for p in s if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W),
                 key=lambda p: -p["imageinfo"][0]["width"] * p["imageinfo"][0]["height"])
    # Dosya adı konunun adıyla başlamalı (yoksa başka kişi ya da taraftar fotoğrafı gelebilir)
    names += [t for p in big if (t := p["title"].removeprefix("File:")).casefold().startswith(subject.casefold())]
    return names


SKIP = re.compile(r"logo|map|harita|flag|bayrak|diagram|chart|graph|coat of arms|arma|screenshot|poster|"
                  r"şehitli|mezar|cemetery|grave|fors|emblem|amblem|rozet|badge|medal|madalya|müze|museum", re.I)
# Çizim, çizgi film, 3D/yapay zekâ görseli haber kartına konmaz (kullanıcı 21.12: "çocukça" görseller)
DRAWN = re.compile(r"cartoon|illustrat|drawing|clip ?art|vector|render|\b3d\b|ai[- ]generated|anime|comic|"
                   r"character|figure|figurine|doll|toy|lego|emoji|\bicon\b|sketch|mascot|karikat|çizim|çizgi", re.I)



# Konu görseli Türkiye'den olmalı (kullanıcı 21.12: Alman polis arabası, yabancı görseller geliyordu).
# Dosya adında ya da kategorisinde Türkiye izi yoksa atlanır.
TR = re.compile(r"turkey|türkiye|turkiye|turkish|türk|istanbul|İstanbul|ankara|izmir|jandarma|emniyet|"
                r"(?-i:[çğışÇĞİŞ])", re.I)  # Türkçe harf (büyük/küçük duyarlı: ı ve İ yoksa i ile eşleşir; ö ü Almancada da var)


def _is_tr(p: dict) -> bool:
    return bool(TR.search(p["title"]) or any(TR.search(c.get("title", "")) for c in p.get("categories", [])))


def _scene_names(keywords: str) -> list[str]:
    """Konu görseli için Commons araması (ör. 'Jandarma aracı'). Yalnız Türkiye'den görseller.
    Sonuç yoksa son kelime atılarak yeniden aranır ('Jandarma aracı' -> 'Jandarma')."""
    words = keywords.split()
    for n in range(len(words), 0, -1):
        found = _scene_try(" ".join(words[:n]))
        if found:
            return found
    return []


def _scene_try(keywords: str) -> list[str]:
    s = _search(keywords, 30)        # filetype: eki aramayı ağırlaştırıyor ("too busy"); jpg aşağıda süzülür
    s.sort(key=lambda p: p.get("index", 0))                  # arama sırası = konuya yakınlık
    # Commons araması alakasız sonuç da getirir: dosya adında ya da kategorisinde aranan kelimelerden
    # en az biri geçmeli; yanlış görsel, görselsiz karttan kötüdür
    words = [k for k in re.findall(r"\w+", keywords.casefold()) if len(k) >= 4]

    def on_topic(p):
        txt = (p["title"] + " " + " ".join(c.get("title", "") for c in p.get("categories", []))).casefold()
        return any(k[:-1] in txt for k in words)
    return [p["title"].removeprefix("File:") for p in s
            if p.get("imageinfo") and p["imageinfo"][0].get("width", 0) >= MIN_W
            and p["imageinfo"][0].get("height", 0) >= MIN_SIDE and not SKIP.search(p["title"])
            and re.search(r"\.jpe?g$", p["title"], re.I)
            and not DRAWN.search(p["title"]) and _is_tr(p) and on_topic(p)][:8]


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
            if not DRAWN.search(h.get("tags", "")) and TR.search(h.get("tags", ""))]   # yalnız Türkiye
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


BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/131.0 Safari/537.36", "Accept-Language": "tr-TR,tr;q=0.9"}
STOCK = re.compile(r"alamy|dreamstime|shutterstock|gettyimages|istockphoto|depositphotos|123rf|adobe\.com|"
                   r"freepik|vecteezy|pinterest|pinimg|wallpaper|facebook|fbcdn|instagram|tiktok", re.I)
JUNK = re.compile(r"yayın akışı|canlı izle|logo|vektör|png|ikon|icon|şablon|template|afiş|poster", re.I)


def _norm(x: str) -> str:
    return x.lower().translate(str.maketrans("çğıöşüâîİ", "cgiosuaii")).replace("-", " ").replace("_", " ")


def _web_urls(q: str, person: bool) -> list[str]:
    """Bing Görseller (kullanıcı 21.12: arama motorundan, Türkiye sonuçları; Google programla erişime kapalı).
    Bing bazen alakasız sonuç döndürür: kişide adın bütün kelimeleri, konuda en az biri başlıkta/adreste geçmeli.
    Stok sitelerinin filigranlı görselleri, çizim ve afişler elenir. Boş gelirse bir kez daha denenir."""
    words = [w for w in _norm(q).split() if len(w) > 2] or [_norm(q)]
    for attempt in range(2):
        if attempt:
            time.sleep(3)
        r = requests.get("https://www.bing.com/images/async", headers=BROWSER, timeout=15,
                         params={"q": q, "first": 0, "count": 35, "mmasync": 1, "setlang": "tr", "cc": "TR"})
        out = []
        for raw in re.findall(r'\sm="(\{.*?\})"', r.text):
            try:
                m = json.loads(html.unescape(raw))
            except ValueError:
                continue
            u, t = m.get("murl", ""), m.get("t", "") + " " + m.get("purl", "")
            hits = sum(w in _norm(t + " " + u) for w in words)
            if (hits == len(words) if person else hits) and u.startswith("http") \
                    and not STOCK.search(u + t) and not DRAWN.search(t) and not JUNK.search(t):
                out.append(u)
        if out:
            return out
    print(f"  ! görsel bulunamadı: {q}")
    return []


def _web_images(q: str, person: bool):
    for u in _web_urls(q, person)[:12]:
        try:
            img = Image.open(io.BytesIO(requests.get(u, headers=BROWSER, timeout=10).content)).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! görsel indirilemedi: {type(e).__name__}")
            continue
        if _good(img):
            yield img, ""


OG = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::src)?["\'][^>]*content=["\']([^"\']+)'
                r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)', re.I)
GENERIC = re.compile(r"logo|share[-_]?img|default|manifest|placeholder|favicon|\.svg|\.gif", re.I)


def _article_images(links: list[str]):
    """Haberin kendi fotoğrafı (kullanıcı 21.12): haberi yazan sitelerin sayfasındaki kapak fotoğrafı
    (og:image). Doğru kişi/olay, Türkiye'den; sunucudan erişim engeli yok (Bing GitHub'dan boş dönüyordu)."""
    seen = set()
    for link in links[:6]:
        try:
            m = OG.search(requests.get(link, headers=BROWSER, timeout=10).text[:400000])
            u = m and urljoin(link, html.unescape(m.group(1) or m.group(2)).strip())   # "/resim.jpg" gibi eksik adres
            if not u or u in seen or GENERIC.search(u):
                continue
            seen.add(u)
            img = Image.open(io.BytesIO(requests.get(u, headers=BROWSER, timeout=10).content)).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! haber fotoğrafı: {type(e).__name__}")
            continue
        if img.width >= 640 and img.height >= 360:      # haber sitelerinin kapakları 660-1280 geniş
            yield img, ""


def _wiki_images(name: str):
    """Yedek: tanınmış kişinin Vikipedi sayfasındaki ana fotoğraf, yalnız büyük boyutluysa (kalite)."""
    for host in ("tr.wikipedia.org", "en.wikipedia.org"):
        try:
            pages = requests.get(f"https://{host}/w/api.php", headers=UA, timeout=10, params={
                "action": "query", "format": "json", "prop": "pageimages", "piprop": "original",
                "titles": name, "redirects": 1}).json()["query"]["pages"]
            src = next(iter(pages.values())).get("original", {}).get("source")
            if not src or not re.search(r"\.jpe?g$", src, re.I):
                continue
            img = Image.open(io.BytesIO(_get(src).content)).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! Vikipedi fotoğrafı: {type(e).__name__}")
            continue
        if _good(img):
            yield img, ""
            return


def _ahash(img: Image.Image) -> int:
    g = list(img.convert("L").resize((8, 8)).getdata()); m = sum(g) / 64
    return sum(1 << i for i, v in enumerate(g) if v > m)


def candidates(w: dict, links: list[str] | None = None):
    """Yalnız tanınmış kişinin/yerin Vikipedi (özgür lisanslı) fotoğrafı.
    Aynı fotoğrafın farklı sitelerdeki kopyası bir kez sayılır. Uygun görsel yoksa fotoğrafsız kart.
    Telegram'da "Fotoğrafı değiştir" her basışta bir sonrakine geçer."""
    subject = (w.get("subject") or "").strip()
    # Haber sitelerinin kendi görselleri KULLANILMAZ (kullanıcı 21.12): üzerinde site adı/filigran çıkıyor
    steps = [("Vikipedi", lambda: _wiki_images(subject) if subject else ())]
    hashes = []
    for label, make in steps:
        try:
            for img, credit in make():
                h = _ahash(img)
                if any(bin(h ^ x).count("1") <= 10 for x in hashes):
                    continue
                hashes.append(h)
                yield img, credit
        except Exception as e:  # noqa: BLE001
            print(f"  ! fotoğraf araması ({label}): {type(e).__name__}: {e}")


def for_story(w: dict, skip: int = 0, links: list[str] | None = None) -> dict | None:
    """skip: kaç aday atlanacak (kullanıcı fotoğrafı beğenmediyse). İkinci farklı fotoğraf varsa 'image2'
    (kartın ikinci sayfası). Aday kalmazsa None: fotoğrafsız kart."""
    out = None
    for i, (img, credit) in enumerate(candidates(w, links)):
        if i < skip:
            continue
        if out is None:
            out = {"image": img, "credit": credit, "image2": None}
        else:
            out["image2"] = img
            break
    return out


def find(subject: str | None) -> dict | None:
    """Vikipedi madde adından {'image', 'credit'} (deneme ve eski çağrılar için)."""
    return for_story({"subject": subject})


def find_scene(keywords: str | None) -> dict | None:
    return for_story({"scene": keywords or ""})
