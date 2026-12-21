"""Haber otomasyonu - komutlar:

  python main.py run          # 5 dakikalık döngü: tara + anlık gönderileri hazırla + kuyruğu işle
  python main.py daily        # "Dün Türkiye'de neler oldu" Reels'i
  python main.py special      # çok önemli gelişme varsa 1-2 dk özel Reels
  python main.py top          # şu an doğrulanmış en önemli haberleri listele (paylaşmaz)
  python main.py demo         # internetsiz örnek karusel + video üretir (tasarım denemesi)
  python main.py check-sources
  python main.py preview      # güncel haberlerin yapay zekâ puanını ve metnini göster (paylaşmaz)
  python main.py check-ai    # Gemini anahtarı ve modeli çalışıyor mu (paylaşmaz)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from bot import design, photo, publish, video, writer
from bot.core import SETTINGS, SOURCES, db
from bot.scan import already_covered, routine_price, run_scan, sources_of, stale_event, top_stories

HASHTAGS = {"gundem": "#gündem #sondakika #haber", "siyaset": "#siyaset #gündem #haber",
            "ekonomi": "#ekonomi #dolar #haber", "deprem": "#deprem #afad #sondakika",
            "dunya": "#dünya #gündem #haber", "magazin": "#magazin #haber", "spor": "#spor #haber"}


def caption(head: str, body: str, sources: list[str], cat: str) -> str:
    src = f"\n\nKaynak: {', '.join(dict.fromkeys(sources))}" if SETTINGS.get("show_sources") else ""
    return f"{head}\n\n{body}{src}"          # örnek sayfalar gibi sade: etiket yığını yok


def enqueue(ref: str, kind: str, cap: str, files: list[str], chars: int = 0) -> None:
    db().execute("INSERT OR IGNORE INTO queue(ref,kind,caption,files,ts,chars) VALUES(?,?,?,?,?,?)",
                 (ref, kind, cap, json.dumps(files), time.time(), chars)).connection.commit()
    print(f"  + kuyruğa eklendi: {kind} {ref}")


def worth_ok(w: dict) -> bool:
    """Günlük özet için: yapay zekâ 'görmeye değer' demediyse alma. Yapay zekâ yoksa kural puanına güvenilir."""
    return w.get("worth") is None or w["worth"] >= SETTINGS["daily"]["min_worth"]


def mark(story_id: str, status: str) -> None:
    db().execute("UPDATE stories SET status=? WHERE id=?", (status, story_id)).connection.commit()


# ---------- Hazırlık ----------
_afad_fail = 0                                         # AFAD'ın üst üste cevap vermediği tur sayısı


def prepare_quakes(max_age: int = 3 * 3600) -> list:
    """Yeni büyük depremlerin kartını hazırlayıp kuyruğa ekler; eklenen ref'leri döndürür."""
    refs = []
    try:
        from bot.quake import fetch_emsc, fetch_quakes, pending_big_quakes
        global _afad_fail
        try:
            fetch_quakes(1)
            if _afad_fail >= 10:
                publish.notify("AFAD yeniden cevap veriyor.")
            _afad_fail = 0
        except Exception as e:  # noqa: BLE001
            _afad_fail += 1
            print(f"  ! AFAD cevap vermedi ({_afad_fail}. kez): {type(e).__name__}: {str(e)[:120]}", flush=True)
            if _afad_fail == 10:
                publish.notify("Uyarı: AFAD 10 kez üst üste cevap vermedi; depremler EMSC'den izleniyor.")
        if _afad_fail:                                     # AFAD yoksa yedek kaynak (aynı deprem iki kez eklenmez)
            fetch_emsc(1)
        for q in pending_big_quakes(max_age):
            files = design.quake_card(q["id"], q["mag"], q["place"], q["depth"], q["ts"])
            mag, dep = f"{q['mag']:.1f}".replace(".", ","), f"{q['depth']:.1f}".replace(".", ",")
            src = "\n\nKaynak: AFAD" if SETTINGS.get("show_sources") else ""
            cap = (f"{q['place']} merkezli {mag} büyüklüğünde deprem meydana geldi. Derinlik {dep} km."
                   f"{src}\n\n{HASHTAGS['deprem']}")
            enqueue(f"q{q['id']}", "carousel", cap, files)
            db().execute("UPDATE quakes SET status='queued' WHERE id=?", (q["id"],)).connection.commit()
            refs.append(f"q{q['id']}")
    except Exception as e:  # noqa: BLE001
        print(f"  ! deprem kontrolü: {type(e).__name__}: {e}", flush=True)
    return refs


def cmd_watch_quakes() -> None:
    """Deprem nöbetçisi: AFAD'ı ~30 sn'de bir kontrol eder, Gemini'yi beklemeden hazır şablonla paylaşır."""
    cfg = SOURCES["quake"]
    end = time.time() + cfg["watch_minutes"] * 60
    while time.time() < end:
        for ref in prepare_quakes(max_age=cfg["watch_max_age_min"] * 60):
            row = db().execute("SELECT * FROM queue WHERE ref=?", (ref,)).fetchone()
            print(f"  ! deprem: {ref}", flush=True)
            if cfg["auto_post"]:                       # yalnızca kullanıcı izin verince açılır
                try:
                    _publish(row)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! paylaşım hatası {ref}: {e}", flush=True)
                    publish.notify(f"Deprem kartı paylaşılamadı ({ref}): {str(e)[:200]}")
            else:
                publish.notify("Deprem kartı hazır (otomatik deprem paylaşımı kapalı):\n\n" + row["caption"],
                               json.loads(row["files"]))
                db().execute("UPDATE queue SET status='shown' WHERE ref=?", (ref,)).connection.commit()
        time.sleep(cfg["watch_seconds"])


def taste_examples(n: int = 15) -> str:
    """Kullanıcının son onayladığı ve reddettiği haber başlıkları: Gemini puanı onun zevkine göre ayarlasın."""
    yes, no = [], []
    for status, data in db().execute("""SELECT q.status, w.data FROM queue q JOIN written w ON w.story=q.ref
            WHERE q.kind='carousel' AND q.status IN ('approved','posted','rejected') AND q.ts >= ?
            ORDER BY q.ts DESC LIMIT 200""", (SETTINGS["publish"].get("taste_since", 0),)):
        h = json.loads(data).get("headline", "")
        lst = no if status == "rejected" else yes
        if h and len(lst) < n:
            lst.append(h)
    if not (yes or no):
        return ""
    fmt = lambda xs: "\n".join(f"- {x}" for x in xs) or "- (yok)"  # noqa: E731
    return ("Sayfa sahibinin zevki (son kararları). Puanı buna göre ayarla: onayladıklarına benzeyen habere "
            "daha yüksek, reddettiklerine benzeyene daha düşük ver; büyük son dakika her zaman yüksek kalır.\n"
            f"Onayladığı haberler:\n{fmt(yes)}\nReddettiği haberler:\n{fmt(no)}\n")


def rank_new() -> None:
    """Yeni doğrulanmış haberleri Gemini'ye yazdırıp önem puanını sakla (her haber bir kez sorulur)."""
    cfg, con, now, asked = SETTINGS["publish"], db(), time.time(), 0
    taste = None
    calls = lambda sec: con.execute("SELECT COUNT(*) FROM ai_calls WHERE ts>=?", (now - sec,)).fetchone()[0]  # noqa: E731
    pool = top_stories(hours=6, limit=60, only_new=True)
    st6 = con.execute("SELECT status, COUNT(*) FROM stories WHERE verified=1 AND last_seen>=? GROUP BY status",
                      (now - 6 * 3600,)).fetchall()
    print(f"  Son 6 saatin doğrulanmış olayları: {dict((r[0], r[1]) for r in st6)}; puanlanacak yeni: {len(pool)}")
    for st in pool:
        if st["score"] < cfg["min_score"] or con.execute("SELECT 1 FROM written WHERE story=?", (st["id"],)).fetchone():
            continue
        if routine_price(st["title"]):                    # rutin altın/döviz/borsa fiyatı (kullanıcı 21.12)
            print(f"  - rutin piyasa fiyatı, atlandı: {st['title'][:70]}")
            mark(st["id"], "skipped"); continue
        if already_covered(st["title"]):
            print(f"  - daha önce gelen olayla aynı, atlandı: {st['title'][:70]}")
            mark(st["id"], "skipped"); continue
        if stale_event(st["title"]):                       # dünkü olayın bugünkü tekrarı (Gemini'ye sorulmaz)
            print(f"  - bayat olay, atlandı: {st['title'][:70]}")
            mark(st["id"], "skipped"); continue
        # Ücretsiz Gemini limitini güne yay; çok önemli görünen haber saatlik sınırı beklemez
        if asked >= cfg["max_ai_per_run"] or calls(86400) >= cfg["max_ai_per_day"] or \
                (calls(3600) >= cfg["max_ai_per_hour"] and st["score"] < 90):
            if asked < cfg["max_ai_per_run"]:
                print(f"  - Gemini sınırı: son 1 saatte {calls(3600)}, son 24 saatte {calls(86400)} çağrı; haber bekliyor")
            return
        asked += 1
        con.execute("INSERT INTO ai_calls VALUES(?)", (time.time(),)); con.commit()
        if taste is None:
            taste = taste_examples()
        w = writer.write_story(st["title"], sources_of(st["id"]), taste)
        if w["worth"] is None:
            print("  - yapay zekâ cevap vermedi; sonraki çalışmada tekrar denenecek")
            return
        print(f"  - önem {w['worth']}/10: {w['headline']}")
        if w["worth"] < cfg["min_worth"]:
            mark(st["id"], "skipped"); continue
        con.execute("INSERT OR REPLACE INTO written VALUES(?,?,?)", (st["id"], w["worth"], json.dumps(w, ensure_ascii=False)))
        con.commit()


def build_card(st, w: dict, names: list[str], urgent: bool, skip: int = 0) -> tuple[list[str], str]:
    """Haber kartı ve açıklama. skip: kullanıcı "Fotoğrafı değiştir" dedikçe sıradaki aday fotoğrafa geçer.
    Wikimedia CC BY fotoğrafında fotoğrafçı ve lisans açıklamanın en sonuna eklenir (lisans şartı)."""
    # Depremde yer adı turistik manzara getiriyor; acı haberde yakışmaz, düz zemin kullanılır
    links = [r["link"] for r in sources_of(st["id"]) if r["link"]]
    ph = None if st["category"] == "deprem" else photo.for_story(w, skip, links)
    files = design.news_card(st["id"], st["category"], w["headline"], w["body"], names,
                             breaking=urgent, photo=ph and ph["image"], photo2=ph and ph["image2"],
                             detail=w["detail"])
    cap = caption(w["headline"], w["detail"], names, st["category"])
    if ph and ph.get("credit"):
        cap += f"\n\n{ph['credit']}"
    return files, cap


def explainer_decision(ref: str, dec: str) -> None:
    """GitHub'da Claude'un yaptığı videolar (bot/claude_video.py):
    /video_<ref>        : açıklamalı video yaptır (kimlik a<ref>)
    /onay_v<kimlik>     : hazır videoyu Reels olarak paylaş
    /duzelt_v<kimlik> … : kullanıcının notuyla videoyu yeniden yaptır (kimlik sonuna -2, -3 …)"""
    from bot import claude_video as cv
    con = db()

    def job_of(story: str) -> dict | None:
        st = con.execute("SELECT data FROM written WHERE story=?", (story,)).fetchone()
        if not st:
            return None
        w = json.loads(st["data"])
        return {"headline": w.get("headline", ""), "body": w.get("body", ""), "detail": w.get("detail", ""),
                "subject": w.get("subject", ""),
                "sources": [{"yayinci": s["publisher"], "baslik": s["title"], "ozet": (s["summary"] or "")[:500]}
                            for s in sources_of(story)[:8]]}
    if dec == "video":
        job = job_of(ref)
        if not job:
            publish.notify(f"Açıklamalı video: haber bulunamadı ({ref})."); return
        ok = cv.request("aciklama", f"a{ref}", job)
        publish.notify("🎬 Açıklamalı video hazırlanıyor. Bitince onaya gelecek (genelde 15-30 dk)." if ok
                       else f"Açıklamalı video başlatılamadı ({ref}).")
        return
    if dec.startswith("duzelt"):
        not_ = dec.partition(":")[2].strip()
        kimlik = ref[1:]
        taban, _, n = kimlik.partition("-")
        yeni = f"{taban}-{int(n or 1) + 1}"
        if taban.startswith("ozet"):
            ok = cv.request("ozet", yeni, {"gun": f"{taban[4:8]}-{taban[8:10]}-{taban[10:12]}"}, not_)
        else:
            job = job_of(taban[1:])
            ok = bool(job) and cv.request("aciklama", yeni, job, not_)
        publish.notify(f"✏️ Video notunla yeniden hazırlanıyor: {not_ or '(not yok)'}" if ok
                       else f"Video yeniden başlatılamadı ({ref}).")
        return
    if dec != "onay" or con.execute("SELECT 1 FROM posts WHERE ref=?", (ref,)).fetchone():
        return                                                     # red ya da zaten paylaşıldı
    info = cv.fetch_ready(ref[1:])
    if not info:
        publish.notify(f"Açıklamalı video bulunamadı ({ref})."); return
    mid = publish.post_reel(info["url"], info["caption"])
    con.execute("INSERT INTO posts(kind,ref,ts,media_id,chars) VALUES('reel',?,?,?,0)", (ref, time.time(), mid))
    con.commit()
    print(f"  ✓ açıklamalı video paylaşıldı: {ref} -> {mid}")


def change_photo(ref: str) -> None:
    """Telegram'da /foto_<ref>: aynı haberi sıradaki fotoğrafla yeniden hazırlayıp yeniden onaya yollar.
    Adaylar bitince kart fotoğrafsız gelir."""
    con = db()
    st = con.execute("""SELECT s.*, w.worth, w.data FROM stories s JOIN written w ON w.story=s.id
                        WHERE s.id=?""", (ref,)).fetchone()
    row = con.execute("SELECT status FROM queue WHERE ref=?", (ref,)).fetchone()
    if not st or not row or row["status"] not in ("waiting", "new"):     # art arda basılırsa da çalışır
        publish.notify(f"Fotoğraf değiştirilemedi: haber bulunamadı ya da artık onay beklemiyor ({ref}).")
        return
    w = json.loads(st["data"])
    w["photo_skip"] = w.get("photo_skip", 0) + 1
    files, cap = build_card(st, w, [s["publisher"] for s in sources_of(ref)],
                            st["worth"] >= SETTINGS["publish"]["urgent_worth"], w["photo_skip"])
    con.execute("UPDATE written SET data=? WHERE story=?", (json.dumps(w, ensure_ascii=False), ref))
    con.execute("UPDATE queue SET files=?, caption=?, status='new' WHERE ref=?",
                (json.dumps(files), cap, ref))                                            # yeniden onaya
    con.commit()
    print(f"  ~ fotoğraf değişti: {ref} ({w['photo_skip']}. aday)")


def prepare_instant() -> None:
    """Sırada bekleyenlerden en önemlisini hazırla."""
    cfg, con = SETTINGS["publish"], db()
    rank_new()
    # Sınır GERÇEK paylaşımları sayar (posts); onaya gönderilen kartlar sayılmaz (21.12: sınır dolu sanıyordu)
    n, last = con.execute("SELECT COUNT(*), MAX(ts) FROM posts WHERE kind!='reel' AND ts>=?", (time.time() - 86400,)).fetchone()
    sent = 0
    for st in con.execute("""SELECT s.*, w.worth, w.data FROM stories s JOIN written w ON w.story=s.id
            WHERE s.status='new' AND s.last_seen>=? ORDER BY w.worth DESC, s.score DESC""", (time.time() - 6 * 3600,)).fetchall():
        urgent = st["worth"] >= cfg["urgent_worth"]        # çok önemli haber sıra ve ara beklemez
        q0, q1 = cfg.get("quiet_hours", [0, 0])
        night = q0 <= time.localtime().tm_hour < q1          # gece: takipçiyi rahatsız etme
        approval = cfg["approval_mode"]                   # onay modunda bekletme yok: karar kullanıcının
        if not approval and not urgent and (night or n >= cfg["max_posts_per_day"] or
                           (last and time.time() - last < cfg["min_minutes_between"] * 60)):
            return
        if already_covered(st["title"]):
            mark(st["id"], "skipped"); continue
        w, names = json.loads(st["data"]), [s["publisher"] for s in sources_of(st["id"])]
        files, cap = build_card(st, w, names, urgent)
        enqueue(st["id"], "carousel", cap, files)
        mark(st["id"], "queued")
        sent += 1
        if not approval or sent >= 5:                      # onaysız: tur başına 1; onaylı: en fazla 5
            return


# ---------- Kuyruk ----------
def _publish(row) -> None:
    files = json.loads(row["files"])
    urls = publish.upload_media(files)
    mid = publish.post_reel(urls[0], row["caption"]) if row["kind"] == "reel" \
        else publish.post_carousel(urls, row["caption"])
    con = db()
    con.execute("INSERT INTO posts(kind,ref,ts,media_id,chars) VALUES(?,?,?,?,?)",
                (row["kind"], row["ref"], time.time(), mid, row["chars"]))
    con.execute("UPDATE queue SET status='posted' WHERE ref=?", (row["ref"],))
    con.commit()
    print(f"  ✓ paylaşıldı: {row['ref']} -> {mid}")


def process_queue() -> None:
    con = db()
    approval = SETTINGS["publish"]["approval_mode"]
    if approval:
        for ref, dec in publish.read_decisions().items():
            if dec == "foto":
                try:
                    change_photo(ref)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! fotoğraf değiştirme {ref}: {type(e).__name__}: {e}")
                continue
            if dec == "video" or dec.startswith("duzelt") or ref.startswith("v"):
                try:
                    explainer_decision(ref, dec)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! açıklamalı video {ref}: {type(e).__name__}: {e}")
                    publish.notify(f"Açıklamalı video işinde hata ({ref}): {type(e).__name__}")
                continue
            con.execute("UPDATE queue SET status=? WHERE ref=? AND status='waiting'",
                        ("approved" if dec == "onay" else "rejected", ref))
        con.commit()
        for row in con.execute("SELECT * FROM queue WHERE status='new'").fetchall():
            files = json.loads(row["files"])
            if not all(Path(f).exists() for f in files):     # önceki işten kalan, görseli silinmiş kayıt
                con.execute("UPDATE queue SET status='expired' WHERE ref=?", (row["ref"],))
                continue
            # Deneme dönemi (21.12): botun kendi kararı görünsün; kullanıcının onay/reddiyle karşılaştırılacak
            wr = con.execute("SELECT worth FROM written WHERE story=?", (row["ref"],)).fetchone()
            note = ""
            if wr and wr[0] is not None:
                note = f"Yapay zekâ puanı {wr[0]}/10 (karar senin).\n\n"
            try:
                if publish.ask_approval(row["ref"], note + row["caption"], files):
                    con.execute("UPDATE queue SET status='waiting' WHERE ref=?", (row["ref"],))
            except Exception as e:  # noqa: BLE001
                print(f"  ! onay isteği {row['ref']}: {e}")
        con.commit()
    ready = "approved" if approval else "new"
    for row in con.execute("SELECT * FROM queue WHERE status=? ORDER BY ts", (ready,)).fetchall():
        try:
            _publish(row)
        except Exception as e:  # noqa: BLE001
            print(f"  ! paylaşım hatası {row['ref']}: {e}")
            con.execute("UPDATE queue SET status='failed' WHERE ref=?", (row["ref"],)); con.commit()
            publish.notify(f"⚠️ Onayladığın paylaşım yapılamadı ({row['ref']}): {str(e)[:150]}")


# ---------- Komutlar ----------
def cmd_run() -> None:
    run_scan()
    try:
        from bot.quake import fetch_quakes
        fetch_quakes(6)                                    # günlük özet için kaydet; paylaşımı nöbetçi yapar
    except Exception as e:  # noqa: BLE001
        print(f"  ! deprem kaydı: {e}")
    prepare_instant()
    process_queue()


def cmd_loop() -> None:
    """GitHub'ın 5 dakikalık zamanlayıcısı güvenilmez (gecikiyor, atlıyor). Bu yüzden tek bir iş ~5,5 saat
    açık kalır: 5 dakikada bir tarar, sabah 08:00'den sonra günün özetini, 2 saatte bir özel Reels'i yapar."""
    from datetime import datetime
    from bot.design import TZ
    end = time.time() + SETTINGS["loop"]["minutes"] * 60
    last_special = 0.0
    # Kart ve videolar (out/) artık veritabanıyla birlikte saklanıyor: yeniden başlamada onay bekleyen dosya
    # kayboluyordu (21.12). Saklanan klasör şişmesin: 2 günden eski dosyalar silinir.
    from bot.core import OUT
    for f in OUT.glob("**/*"):
        if f.is_file() and time.time() - f.stat().st_mtime > 2 * 86400:
            f.unlink(missing_ok=True)
    while time.time() < end:
        start = time.time()
        for name, fn in [("tarama", cmd_run)]:
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                print(f"  ! {name}: {type(e).__name__}: {e}", flush=True)
        now = datetime.now(TZ)
        ref = f"gs{time.strftime('%Y%m%d')}"
        con0 = db()                                     # paylaşılamayan (dosyası kaybolan) özet bir kez yeniden yapılır
        if con0.execute("SELECT 1 FROM queue WHERE ref=? AND status IN ('failed','expired')", (ref,)).fetchone() \
                and not con0.execute("SELECT 1 FROM daily_tried WHERE day=?", (ref + "_r",)).fetchone():
            con0.execute("DELETE FROM queue WHERE ref=?", (ref,))
            con0.execute("DELETE FROM daily_tried WHERE day=?", (ref,))
            con0.execute("INSERT INTO daily_tried VALUES(?)", (ref + "_r",)); con0.commit()
        if SETTINGS["daily"].get("enabled", True) and now.hour >= SETTINGS["loop"]["daily_hour"] and not db().execute(
                "SELECT 1 FROM queue WHERE ref=?", (ref,)).fetchone() and not db().execute(
                "SELECT 1 FROM daily_tried WHERE day=?", (ref,)).fetchone():
            db().execute("INSERT INTO daily_tried VALUES(?)", (ref,)).connection.commit()   # günde bir kez dene
            try:
                cmd_daily()
            except Exception as e:  # noqa: BLE001
                print(f"  ! günlük özet: {type(e).__name__}: {e}", flush=True)
        if time.time() - last_special >= 2 * 3600:
            last_special = time.time()
            try:
                cmd_special()
            except Exception as e:  # noqa: BLE001
                print(f"  ! özel Reels: {type(e).__name__}: {e}", flush=True)
        # Tarama 5 dakikada bir; Telegram kararları (onay, red, fotoğraf değiştir) 20 saniyede bir okunur
        wake = start + SETTINGS["loop"].get("scan_seconds", 300)
        while time.time() < wake - 5:
            time.sleep(min(20, max(1, wake - time.time())))
            try:
                process_queue()
            except Exception as e:  # noqa: BLE001
                print(f"  ! kuyruk: {type(e).__name__}: {e}", flush=True)


def same_event_groups(stories) -> list[list]:
    """Günlük özet için: aynı olayı anlatan haberleri grupla (şehit haberi + bakanlık açıklaması, aynı depremin
    iki haberi...). Kök kelimelerden en az 2'si ve küçük olanın üçte biri ortaksa aynı olay sayılır."""
    from bot.core import normalize_title
    from bot.scan import _keywords
    common_words = {"kişi", "oldu", "öldü", "için", "ile", "yaral", "açıkl", "son", "dakik", "haber", "türki",
                    "bir", "iki", "üç", "daha", "olan", "yeni", "büyük", "hayat", "kaybe", "gözal", "tutuk"}
    groups: list[tuple[set, list]] = []
    for st in stories:
        kw = {w for w in _keywords(normalize_title(st["title"])) if w not in common_words and not w.isdigit()}
        for gk, g in groups:
            common = len(kw & gk)
            if common >= 2 and common >= min(len(kw), len(gk)) / 3:
                g.append(st); gk |= kw; break
        else:
            groups.append((set(kw), [st]))
    return [g for _, g in groups]


def cmd_daily() -> None:
    from bot import tts
    cfg = SETTINGS["daily"]
    from datetime import datetime
    from bot.design import TZ
    now = datetime.now(TZ)                                 # gün sonu: bugün 00:00'dan beri (en az 8 saat)
    run_scan()                                             # özet işi ayrı çalışır: önce güncel haberleri al
    # Puan saat geçtikçe düşer (bayatlama); akşam sabahki haber eşiğin altında kalıyordu: yalnız yayıncı sayısına bak
    pool = top_stories(hours=max(8, now.hour + now.minute / 60), limit=200)
    cands = sorted((s for s in pool if s["publishers"] >= cfg["min_publishers"]),
                   key=lambda s: (-s["publishers"], -s["score"]))[:cfg["candidates"]]
    print(f"Gün sonu: bugün {len(pool)} doğrulanmış olay, {len(cands)} aday")
    groups = same_event_groups(cands)                      # aynı olayın farklı haberleri tek madde olur
    cands = [g[0] for g in groups]
    items = [(g[0]["title"], [src for s in g for src in sources_of(s["id"])]) for g in groups]
    ref0 = f"gs{time.strftime('%Y%m%d')}"
    n = db().execute("SELECT COUNT(*) FROM daily_tried WHERE day LIKE ?", (ref0 + "_d%",)).fetchone()[0]   # erteleme sayısı
    # TEK yapay zekâ çağrısı; Gemini yarım saattir yazamıyorsa son denemede Claude yazar (yedek, kullanıcı 21.12)
    texts = writer.write_daily(items, claude=n >= 6) if items else []
    for t, s, (_, srcs) in zip(texts, cands, items):
        t["category"] = s["category"]
        t["links"] = [r["link"] for r in srcs if r["link"]]
    texts = [t for t in texts if not t.get("same_as")]     # Gemini "bu, önceki maddeyle aynı olay" dediyse at
    # Yapay zekânın yazamadığı haber atılır: yalnız başlık okunan özet gönderilmez (kullanıcı 21.12).
    # Hiçbiri ya da yetecek kadarı yazılamadıysa (Gemini yoğun) özet ertelenir, döngü 5 dk sonra yine dener.
    ok = [t for t in texts if t.get("ai") is not False]
    if len(ok) < cfg["min_items"]:
        con = db()
        if n < 7:
            con.execute("DELETE FROM daily_tried WHERE day=?", (ref0,))
            con.execute("INSERT OR IGNORE INTO daily_tried VALUES(?)", (f"{ref0}_d{n + 1}",)); con.commit()
            print(f"Günlük özet ertelendi: yapay zekâ yalnız {len(ok)} haberi yazabildi ({n}. deneme)")
        else:
            from bot import publish
            publish.notify("⚠️ Günlük özet bugün yapılamadı: Gemini yarım saat cevap vermedi, yedek Claude da yazamadı.")
            print("Günlük özet yapılamadı: yapay zekâ cevap vermedi")
        return
    texts = ok
    texts = sorted((t for t in texts if worth_ok(t)), key=lambda t: -(t.get("worth") or 0))[:cfg["max_items"]]
    limit = cfg.get("max_seconds", 115)                    # en önemsizden kırp
    while len(texts) > cfg["min_items"] and 8 + sum(len(t["tts"]) / 16.5 + 0.7 for t in texts) > limit:
        texts.pop()
    if len(texts) < cfg["min_items"]:
        print(f"Günlük özet yapılmadı: sadece {len(texts)} değerli haber var."); return
    for t in texts:                                        # her habere kendi haber fotoğrafı (yoksa koyu zemin)
        ph = None if t.get("category") == "deprem" else photo.for_story(t, 0, t.get("links"))
        if ph:
            t["photo"], t["credit"] = ph["image"], ph.get("credit", "")
    segs = video.daily_segments(texts)
    need = sum(len(s["tts"]) for s in segs)
    if need > tts.budget_left():
        print(f"Azure karakter bütçesi yetmiyor ({need} > {tts.budget_left()})"); return
    if not tts.ready():
        print("Günlük özet yapılmadı: Azure ses anahtarı GitHub'a eklenmemiş."); return
    path, chars = video.render(segs, f"daily_{time.strftime('%Y%m%d')}")
    cap = "Bugün Türkiye'de neler oldu? Günün özeti 👇\n\n" + "\n".join(
        f"{i}. {t['headline']}" for i, t in enumerate(texts, 1))
    credits = list(dict.fromkeys(t["credit"] for t in texts if t.get("credit")))
    if credits:                                            # Wikimedia CC BY lisans şartı: en sonda
        cap += "\n\n" + "\n".join(credits)
    ref = f"gs{time.strftime('%Y%m%d')}"
    if db().execute("SELECT 1 FROM queue WHERE ref=?", (ref,)).fetchone():   # aynı gün yeniden yapıldıysa
        ref += time.strftime("_%H%M")
    no_ai = [i for i, t in enumerate(texts, 1) if t.get("ai") is False]
    if no_ai:                                              # kullanıcı onaylamadan önce bilsin (21.12)
        from bot import publish
        which = "hiçbirini" if len(no_ai) == len(texts) else ", ".join(map(str, no_ai)) + ". haberi"
        publish.notify(f"⚠️ Günlük özet: yapay zekâ {which} yazamadı. O haberlerde yalnız başlık okunuyor. "
                       "Onaylamadan önce dinle.")
    enqueue(ref, "reel", cap, [str(path)], chars)
    process_queue()


def cmd_special() -> None:
    from bot import tts
    today = db().execute("SELECT COUNT(*) FROM queue WHERE kind='reel' AND ref LIKE 'sp%' AND ts>=?",
                         (time.time() - 86400,)).fetchone()[0]
    cfg = SETTINGS["special"]
    if today >= cfg["max_per_day"]:
        return
    for st in top_stories(hours=6, limit=1):
        if st["score"] < cfg["min_score"] or st["publishers"] < cfg["min_publishers"]:
            print("Özel Reels gerektiren büyük gelişme yok."); return
        if db().execute("SELECT 1 FROM queue WHERE ref=?", (f"sp{st['id']}",)).fetchone():
            return
        srcs = sources_of(st["id"])
        w = writer.write_story(st["title"], srcs)
        if (w.get("worth") or 0) < 9:                      # özel Reels: sadece 9-10 puanlık gelişmeler
            print(f"  - özel Reels'e değmez ({w['worth']}/10)"); return
        import re
        sents = [s for s in re.split(r"(?<=[.!?])\s+", w["body"]) if s][:4]
        segs = video.special_segments(w["headline"], sents, st["category"])
        if sum(len(s["tts"]) for s in segs) > tts.budget_left():
            return
        path, chars = video.render(segs, f"sp_{st['id']}")
        names = [s["publisher"] for s in srcs]
        enqueue(f"sp{st['id']}", "reel", caption(w["headline"], w["body"], names, st["category"]),
                [str(path)], chars)
    process_queue()


def cmd_top() -> None:
    run_scan()
    for s in top_stories(hours=6, limit=15):
        print(f"{s['score']:5.1f}  [{s['category']:7}] ({s['publishers']} kaynak)  {s['title']}")


def cmd_preview() -> None:
    """Güncel haberleri yapay zekâya yazdırıp puanlatır; kuyruğa eklemez, paylaşmaz."""
    run_scan()
    for st in top_stories(hours=24, limit=10):
        w = writer.write_story(st["title"], sources_of(st["id"]))
        if w["worth"] is None:
            print(f"\n[yapay zekâ cevap vermedi] {st['title']}"); continue
        verdict = "DEĞER" if w["worth"] >= SETTINGS["publish"]["min_worth"] else "ELENİR"
        print(f"\n{verdict} {w['worth']}/10 | {st['publishers']} yayıncı | kaynak başlığı: {st['title']}"
              f"\n  Başlık: {w['headline']}\n  Görsel: {w['body']}\n  Açıklama: {w['detail']}\n  Fotoğraf: {w.get('subject') or '-'}")
        time.sleep(5)                                      # ücretsiz katmanın dakikalık sınırına takılmasın


def cmd_check_sources() -> None:
    from bot.core import SOURCES
    from bot.scan import _fetch
    for f in SOURCES["feeds"]:
        _, entries = _fetch(f)
        print(f"{'OK ' if entries else 'YOK'} {len(entries):3}  {f['publisher']}")


def cmd_check_ai() -> None:
    """Gemini'ye tek örnek istek atar; paylaşım yapmaz, kuyruğa eklemez."""
    w = writer.write_story("Merkez Bankası politika faizini 2,5 puan indirdi", [
        {"publisher": "Örnek A", "title": "Merkez Bankası faizi 2,5 puan indirdi",
         "summary": "Para Politikası Kurulu politika faizini 2,5 puan düşürdü."},
        {"publisher": "Örnek B", "title": "Faiz kararı açıklandı",
         "summary": "Kurul, politika faizinde 2,5 puanlık indirime gitti."}])
    print(json.dumps(w, ensure_ascii=False, indent=2))
    if w["worth"] is None:
        print("Gemini ÇALIŞMADI (yukarıdaki yapay zekâsız yedek metin)."); sys.exit(1)
    print("Gemini çalışıyor.")


def cmd_telegram_id() -> None:
    """Bota mesaj atan kişiye kendi sohbet numarasını Telegram'dan yollar (numara kayıtlara yazılmaz)."""
    res = publish._tg("getUpdates", data={"timeout": 0}) or {}
    chats = {u["message"]["chat"]["id"] for u in res.get("result", []) if u.get("message", {}).get("chat", {}).get("type") == "private"}
    for c in chats:
        publish._tg("sendMessage", data={"chat_id": c, "text": f"Sohbet numaran: {c}\nBunu GitHub Secrets'a TELEGRAM_CHAT_ID olarak ekle."})
    print(f"{len(chats)} sohbete numara gönderildi" if chats else "Önce Telegram'da bota bir mesaj at, sonra tekrar çalıştır.")


def cmd_test_card() -> None:
    """Örnek haber ve deprem kartını Telegram'a yollar; Instagram'a bir şey paylaşmaz."""
    news = design.news_card("deneme", "ekonomi", "Asgari ücret net 28.075 lira oldu",
                            "Yeni tutar 1 Ocak'tan itibaren geçerli olacak. Artış oranı yüzde 27.", ["AA"])
    quake = design.quake_card("deneme", 4.8, "Akdeniz (Antalya açıkları)", 9.2, time.time())
    publish.notify("Deneme haber kartı (örnek metin, gerçek haber değil)", news)
    publish.notify("Deneme deprem kartı (örnek, gerçek deprem değil)", quake)
    print("kartlar gönderildi" if os.environ.get("TELEGRAM_CHAT_ID") else "Telegram ayarlı değil")


def cmd_check_tts() -> None:
    """Gemini sesiyle örnek seslendirme yapıp Telegram'a yollar; paylaşım yapmaz."""
    from pathlib import Path
    from bot import tts
    out = Path("data/ses_deneme.mp3"); out.parent.mkdir(exist_ok=True)
    tts.synth("20 Aralık 2026. Türkiye gündeminin özeti. Asgari ücret net yirmi sekiz bin yetmiş beş lira oldu. "
              "Yeni tutar bir Ocak'tan itibaren geçerli olacak.", out)
    print(f"model: {tts.USED['model']}, süre: {tts.duration(out):.1f} sn")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if chat and tts.USED["model"]:
        with open(out, "rb") as fh:
            publish._tg("sendAudio", data={"chat_id": chat, "caption": f"Gemini ses denemesi ({tts.USED['model']})"},
                        files={"audio": fh})


def cmd_demo() -> None:
    """İnternetsiz tasarım denemesi."""
    print(design.news_card("demo", "ekonomi", "Merkez Bankası politika faizini yüzde 2,5 puan indirdi",
                          "Türkiye Cumhuriyet Merkez Bankası Para Politikası Kurulu, politika faizini "
                          "yüzde 2,5 puan düşürdü. Kurul, enflasyondaki düşüş eğiliminin sürdüğünü "
                          "açıkladı. Bir sonraki toplantı ocak ayında yapılacak.",
                          ["AA", "TRT Haber", "NTV"]))
    print(design.quake_card("demo", 4.9, "Sındırgı (Balıkesir)", 7.3, time.time()))
    items = [
        {"headline": "Merkez Bankası faizi 2,5 puan indirdi", "category": "ekonomi",
         "tts": "Merkez Bankası politika faizini yüzde iki buçuk puan indirdi."},
        {"headline": "Balıkesir'de 4,9 büyüklüğünde deprem", "category": "deprem",
         "tts": "Balıkesir Sındırgı'da dört virgül dokuz büyüklüğünde deprem meydana geldi."},
        {"headline": "Meclis'te yeni vergi düzenlemesi kabul edildi", "category": "siyaset",
         "tts": "Türkiye Büyük Millet Meclisi'nde yeni vergi düzenlemesi kabul edildi."},
    ]
    path, chars = video.render(video.daily_segments(items), "demo_daily")
    print(path, f"{chars} karakter")


if __name__ == "__main__":
    cmds = {"run": cmd_run, "daily": cmd_daily, "special": cmd_special, "top": cmd_top,
            "demo": cmd_demo, "check-sources": cmd_check_sources, "check-ai": cmd_check_ai,
            "preview": cmd_preview, "watch-quakes": cmd_watch_quakes, "telegram-id": cmd_telegram_id, "test-card": cmd_test_card, "check-tts": cmd_check_tts, "loop": cmd_loop}
    c = sys.argv[1] if len(sys.argv) > 1 else "run"
    if c not in cmds:
        print(__doc__); sys.exit(1)
    cmds[c]()
