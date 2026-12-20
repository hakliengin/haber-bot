"""5 dakikalık tarama: RSS çek -> kaydet -> aynı olayı anlatan haberleri grupla
-> doğrula (en az N farklı yayıncı) -> önem puanı ver. Yapay zekâ KULLANMAZ (sıfır token)."""
from __future__ import annotations

import calendar
import re
import time
from concurrent.futures import ThreadPoolExecutor

import feedparser
import requests
from rapidfuzz import fuzz

from .core import SETTINGS, SOURCES, clean_html, db, normalize_title, tr_lower, uid

UA = {"User-Agent": "Mozilla/5.0 (compatible; HaberBot/1.0; RSS reader)"}


def _fetch(feed: dict) -> tuple[dict, list]:
    try:
        r = requests.get(feed["url"], headers=UA, timeout=15)
        r.raise_for_status()
        return feed, feedparser.parse(r.content).entries
    except Exception as e:  # noqa: BLE001
        print(f"  ! {feed['publisher']}: {e.__class__.__name__}")
        return feed, []


def _ts(entry) -> float:
    for k in ("published_parsed", "updated_parsed"):
        if entry.get(k):
            return calendar.timegm(entry[k])
    return time.time()


def ingest(parsed: list[tuple[dict, list]]) -> int:
    con, now, n = db(), time.time(), 0
    for feed, entries in parsed:
        for e in entries:
            title = clean_html(e.get("title", ""))
            if not title:
                continue
            link = e.get("link", "")
            aid = uid(feed["publisher"], link or title)
            pub = min(_ts(e), now)
            if now - pub > 36 * 3600:
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO articles VALUES(?,?,?,?,?,?,?,?,?,NULL)",
                (aid, feed["publisher"], feed["tier"], title, normalize_title(title),
                 clean_html(e.get("summary", ""))[:600], link, pub, now))
            n += cur.rowcount
    con.commit()
    return n


# ---------- Kategori ve önem (kural tabanlı) ----------
CATS = {
    "deprem": ["deprem", "afad", "kandilli", "sarsıntı", "artçı"],
    "siyaset": ["tbmm", "meclis", "cumhurbaşkanı", "erdoğan", "chp", "akp", "ak parti", "mhp",
                "bakan", "seçim", "milletvekili", "parti", "kabine", "özel", "bahçeli"],
    "ekonomi": ["dolar", "euro", "faiz", "enflasyon", "merkez bankası", "borsa", "asgari ücret",
                "zam", "akaryakıt", "benzin", "motorin", "altın", "tüik", "vergi", "emekli"],
    "dunya": ["abd", "rusya", "ukrayna", "israil", "gazze", "ab ", "avrupa", "nato", "çin",
              "iran", "suriye", "trump", "putin", "almanya", "fransa", "yunanistan"],
    "spor": ["galatasaray", "fenerbahçe", "beşiktaş", "trabzonspor", "milli takım", "maç",
             "gol", "uefa", "süper lig", "transfer"],
    "magazin": ["ünlü", "oyuncu", "şarkıcı", "dizi", "boşandı", "evlendi", "magazin"],
}
HOT = {  # puan ekleyen kelimeler (halkı doğrudan ilgilendirenler)
    "son dakika": 10, "flaş": 8, "hayatını kaybetti": 12, "öldü": 10, "şehit": 15,
    "yaralı": 6, "patlama": 12, "yangın": 8, "sel": 8, "saldırı": 12, "gözaltı": 5,
    "tutuklandı": 6, "asgari ücret": 15, "emekli": 10, "zam": 10, "faiz": 10,
    "enflasyon": 10, "okullar tatil": 15, "kar tatili": 12, "seçim": 10, "istifa": 10,
    "deprem": 10, "tsunami": 20, "savaş": 12, "ateşkes": 10,
    # cebe, hayata, güvenliğe doğrudan dokunanlar
    "resmi gazete": 12, "yürürlüğe": 10, "kanun": 8, "yasa": 8, "kira": 10, "doğalgaz": 10,
    "elektrik": 8, "akaryakıt": 10, "benzin": 8, "motorin": 8, "vergi": 8, "maaş": 10,
    "memur": 8, "sgk": 8, "ösym": 10, "meb": 8, "sınav": 6, "tatil": 6, "yasak": 8,
    "salgın": 12, "virüs": 8, "tahliye": 10, "kayıp": 6, "uçak": 4, "maden": 8, "göçük": 12,
}
# Siyasilerin kendi arasındaki atışmalar, laf dalaşı, sosyal medya polemikleri: paylaşılmaz
NOISE = ["tepki gösterdi", "tepki", "yanıt verdi", "cevap verdi", "sert sözler", "çıkış yaptı",
         "göndermesi", "gönderme", "hedef aldı", "tiye aldı", "atışma", "polemik", "kapışma",
         "eleştirdi", "eleştiri", "sosyal medya", "paylaşımı", "gündem oldu", "olay sözler",
         "olay yaratan", "salvo", "yüklendi", "tartışma", "kavga", "iddia etti", "suçladı",
         "ne dedi", "şok sözler", "bombaladı", "kızdı", "ayar verdi", "çağrısı yaptı"]
COLD = ["burç", "tarif", "galeri", "foto", "izle", "reklam", "kampanya", "indirim", "masterchef",
        "survivor", "dizi", "yarışma", "eleme", "kim oldu", "nedir", "nasıl yapılır", "ne zaman",
        "hangi kanalda", "yol açabilir", "uzmanı uyardı", "faydaları", "doğru bilinen", "cilt",
        "rüya", "hava durumu", "namaz vakti", "şans oyunu", "milli piyango sonuç", "puan durumu"]


def is_clickbait(title: str) -> bool:
    letters = [c for c in title if c.isalpha()]
    upper = sum(c.isupper() for c in letters) / max(1, len(letters))
    return "|" in title or upper > 0.6 or title.rstrip().endswith("?")


def _has(t: str, k: str) -> bool:
    """Kelime başından eşleşme: 'zam' -> 'zamlandı' evet, 'egzama' hayır."""
    return re.search(r"(?<![\wçğıöşü])" + re.escape(k.strip()), t) is not None


def categorize(text: str) -> str:
    t = tr_lower(text)
    best, hits = "gundem", 0
    for cat, kws in CATS.items():
        h = sum(1 for k in kws if _has(t, k))
        if h > hits:
            best, hits = cat, h
    return best


def score_story(title: str, publishers: int, tiers: list[int], age_h: float) -> float:
    t = tr_lower(title)
    s = 18 * min(publishers, 6)                       # kaç farklı yayıncı -> en güçlü sinyal
    s += 8 * sum(1 for x in tiers if x == 1)          # ajans/kamu yayıncısı teyidi
    s += sum(v for k, v in HOT.items() if _has(t, k))
    s -= 25 * sum(1 for k in COLD if _has(t, k))
    if is_clickbait(title):
        s -= 40
    if any(_has(t, k) for k in NOISE):
        s -= 45                                        # laf dalaşı: neredeyse hiç geçemez
    if categorize(title) in ("magazin", "spor"):
        s -= 15                                        # gündemde öncelik halkı etkileyenlerde
    s -= 3 * max(0.0, age_h - 2)                      # bayatladıkça düşer
    return round(max(0.0, min(100.0, s)), 1)


def cluster() -> int:
    """Son X saatteki haberleri benzer başlıklara göre olay (story) gruplarına ayır."""
    cfg = SETTINGS["verify"]
    con, now = db(), time.time()
    since = now - cfg["window_hours"] * 3600
    rows = con.execute("SELECT * FROM articles WHERE published>=? ORDER BY published", (since,)).fetchall()
    stories: dict[str, dict] = {}
    for r in con.execute("SELECT DISTINCT story FROM articles WHERE story IS NOT NULL AND published>=?", (since,)):
        arts = [a for a in rows if a["story"] == r["story"]]
        if arts:
            stories[r["story"]] = {"norms": [a["norm"] for a in arts], "arts": arts}

    for a in rows:
        if a["story"]:
            continue
        best, best_s = None, 0.0
        for sid, st in stories.items():
            sc = max(fuzz.token_set_ratio(a["norm"], n) for n in st["norms"][-6:])
            if sc > best_s:
                best, best_s = sid, sc
        if best and best_s >= cfg["match_threshold"]:
            stories[best]["norms"].append(a["norm"]); stories[best]["arts"].append(a)
            sid = best
        else:
            sid = a["id"]
            stories[sid] = {"norms": [a["norm"]], "arts": [a]}
        con.execute("UPDATE articles SET story=? WHERE id=?", (sid, a["id"]))

    _merge_similar(con, stories)
    verified = 0
    for sid, st in stories.items():
        arts = st["arts"]
        pubs = {a["publisher"] for a in arts}
        tiers = [min(a["tier"] for a in arts if a["publisher"] == p) for p in pubs]
        # Başlık olarak en güvenilir (tier 1) yayıncınınkini seç
        head = sorted(arts, key=lambda a: (a["tier"], a["published"]))[0]["title"]
        first, last = min(a["published"] for a in arts), max(a["published"] for a in arts)
        ok = int(len(pubs) >= cfg["min_publishers"])
        verified += ok
        sc = score_story(head, len(pubs), tiers, (now - first) / 3600)
        con.execute("""INSERT INTO stories(id,title,category,score,publishers,first_seen,last_seen,verified)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,
            category=excluded.category, score=excluded.score, publishers=excluded.publishers,
            last_seen=excluded.last_seen, verified=excluded.verified""",
                    (sid, head, categorize(head), sc, len(pubs), first, last, ok))
    con.commit()
    return verified


def _keywords(norm: str) -> set[str]:
    return {w[:5] for w in norm.split() if len(w) >= 3}   # kök yaklaşımı: ilk 5 harf


def _merge_similar(con, stories: dict) -> None:
    """Aynı olayı farklı kelimelerle anlatan grupları birleştir: anahtar kök kelimelerin
    en az yarısı ve en az 3 tanesi ortaksa aynı olaydır."""
    ids = sorted(stories, key=lambda k: -len(stories[k]["arts"]))
    for i, a in enumerate(ids):
        if a not in stories:
            continue
        ka = set().union(*(_keywords(n) for n in stories[a]["norms"]))
        for b in ids[i + 1:]:
            if b not in stories:
                continue
            kb = set().union(*(_keywords(n) for n in stories[b]["norms"]))
            common = len(ka & kb)
            if common >= 3 and common >= 0.5 * min(len(ka), len(kb)):
                stories[a]["norms"] += stories[b]["norms"]; stories[a]["arts"] += stories[b]["arts"]
                con.execute("UPDATE articles SET story=? WHERE story=?", (a, b))
                con.execute("DELETE FROM stories WHERE id=?", (b,))
                del stories[b]
                ka |= kb


def run_scan() -> None:
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        parsed = list(ex.map(_fetch, SOURCES["feeds"]))
    new = ingest(parsed)
    ver = cluster()
    print(f"Tarama: {new} yeni haber, {ver} doğrulanmış olay ({time.time()-t0:.1f} sn)")


def top_stories(hours: float = 24, limit: int = 10, only_new: bool = False):
    con = db()
    q = "SELECT * FROM stories WHERE verified=1 AND score>0 AND first_seen>=?"
    if only_new:
        q += " AND status='new'"
    return con.execute(q + " ORDER BY score DESC LIMIT ?", (time.time() - hours * 3600, limit)).fetchall()


def sources_of(story_id: str) -> list:
    return db().execute("SELECT publisher, title, summary, link FROM articles WHERE story=? ORDER BY tier",
                        (story_id,)).fetchall()


def already_covered(title: str, hours: float = 24) -> bool:
    """Son X saatte kuyruğa alınmış/paylaşılmış bir olayla aynı mı? (tekrar paylaşımı önler)"""
    k = _keywords(normalize_title(title))
    for r in db().execute("SELECT title FROM stories WHERE status!='new' AND last_seen>=?",
                          (time.time() - hours * 3600,)):
        kr = _keywords(normalize_title(r["title"]))
        common = len(k & kr)
        if common >= 3 and common >= 0.5 * min(len(k), len(kr)):
            return True
    return False
