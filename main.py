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
import sys
import time

from bot import design, photo, publish, video, writer
from bot.core import SETTINGS, db
from bot.scan import already_covered, run_scan, sources_of, top_stories, turkey_abroad

HASHTAGS = {"gundem": "#gündem #sondakika #haber", "siyaset": "#siyaset #gündem #haber",
            "ekonomi": "#ekonomi #dolar #haber", "deprem": "#deprem #afad #sondakika",
            "dunya": "#dünya #gündem #haber", "magazin": "#magazin #haber", "spor": "#spor #haber"}


def caption(head: str, body: str, sources: list[str], cat: str) -> str:
    src = f"\n\nKaynak: {', '.join(dict.fromkeys(sources))}" if SETTINGS.get("show_sources") else ""
    return f"{head}\n\n{body}{src}\n\n{HASHTAGS.get(cat, '#haber')} #türkiye"


def enqueue(ref: str, kind: str, cap: str, files: list[str], chars: int = 0) -> None:
    db().execute("INSERT OR IGNORE INTO queue(ref,kind,caption,files,ts,chars) VALUES(?,?,?,?,?,?)",
                 (ref, kind, cap, json.dumps(files), time.time(), chars)).connection.commit()
    print(f"  + kuyruğa eklendi: {kind} {ref}")


def posts_today() -> int:
    return db().execute("SELECT COUNT(*) FROM posts WHERE ts>=?", (time.time() - 86400,)).fetchone()[0]


def last_post_age_min() -> float:
    t = db().execute("SELECT MAX(ts) FROM posts WHERE kind!='reel'").fetchone()[0]
    return (time.time() - t) / 60 if t else 1e9


def worth_ok(w: dict) -> bool:
    """Günlük özet için: yapay zekâ 'görmeye değer' demediyse alma. Yapay zekâ yoksa kural puanına güvenilir."""
    return w.get("worth") is None or w["worth"] >= SETTINGS["daily"]["min_worth"]


def mark(story_id: str, status: str) -> None:
    db().execute("UPDATE stories SET status=? WHERE id=?", (status, story_id)).connection.commit()


# ---------- Hazırlık ----------
def prepare_quakes() -> None:
    try:
        from bot.quake import fetch_quakes, pending_big_quakes
        fetch_quakes(6)
        for q in pending_big_quakes():
            files = design.quake_card(q["id"], q["mag"], q["place"], q["depth"], q["ts"])
            mag, dep = f"{q['mag']:.1f}".replace(".", ","), f"{q['depth']:.1f}".replace(".", ",")
            src = "\n\nKaynak: AFAD" if SETTINGS.get("show_sources") else ""
            cap = (f"{q['place']} merkezli {mag} büyüklüğünde deprem meydana geldi. Derinlik {dep} km."
                   f"{src}\n\n{HASHTAGS['deprem']}")
            enqueue(f"q{q['id']}", "carousel", cap, files)
            db().execute("UPDATE quakes SET status='queued' WHERE id=?", (q["id"],)).connection.commit()
    except Exception as e:  # noqa: BLE001
        print(f"  ! deprem kontrolü: {e}")


def prepare_instant() -> None:
    cfg = SETTINGS["publish"]
    if posts_today() >= cfg["max_posts_per_day"] or last_post_age_min() < cfg["min_minutes_between"]:
        return
    asked = 0
    for st in top_stories(hours=6, limit=20, only_new=True):
        srcs = sources_of(st["id"])
        # Türkiye'yi ilgilendiren dış gelişmeleri az yayıncı verir: eşik düşük, son kararı yapay zekâ verir
        abroad = turkey_abroad([s["title"] for s in srcs], [s["summary"] for s in srcs])
        pre = "abroad" if abroad else "instant"
        if st["score"] < cfg[f"{pre}_min_score"] or st["publishers"] < cfg[f"{pre}_min_publishers"]:
            continue                                       # henüz yeterince yayılmadı, sonra tekrar bakılır
        if already_covered(st["title"]):
            mark(st["id"], "skipped"); continue
        used = db().execute("SELECT COUNT(*) FROM ai_calls WHERE ts>=?", (time.time() - 86400,)).fetchone()[0]
        if asked >= cfg["max_ai_per_run"] or used >= cfg["max_ai_per_day"]:
            return                                         # ücretsiz Gemini limitini koru
        asked += 1
        db().execute("INSERT INTO ai_calls VALUES(?)", (time.time(),)).connection.commit()
        w = writer.write_story(st["title"], srcs)          # tek yapay zekâ çağrısı (+ değer puanı)
        if w["worth"] is None:
            print("  - yapay zekâ cevap vermedi, haber değeri ölçülemedi; sonraki çalışmada tekrar denenecek")
            return
        if w["worth"] < cfg["min_worth"]:
            print(f"  - değmez ({w['worth']}/10): {st['title']}")
            mark(st["id"], "skipped"); continue
        names = [s["publisher"] for s in srcs]
        # Depremde yer adı turistik manzara getiriyor; acı haberde yakışmaz, düz zemin kullanılır
        ph = None if st["category"] == "deprem" else photo.find(w.get("subject"))
        files = design.news_card(st["id"], st["category"], w["headline"], w["body"], names,
                                 breaking=w["worth"] >= 9, photo=ph and ph["image"])
        cap = caption(w["headline"], w["detail"], names, st["category"])
        enqueue(st["id"], "carousel", f"{cap}\n\n{ph['credit']}" if ph else cap, files)
        db().execute("UPDATE stories SET status='queued' WHERE id=?", (st["id"],)).connection.commit()
        return                                             # çalışma başına en fazla 1 anlık gönderi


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
            con.execute("UPDATE queue SET status=? WHERE ref=? AND status='waiting'",
                        ("approved" if dec == "onay" else "rejected", ref))
        con.commit()
        for row in con.execute("SELECT * FROM queue WHERE status='new'").fetchall():
            if publish.ask_approval(row["ref"], row["caption"], json.loads(row["files"])):
                con.execute("UPDATE queue SET status='waiting' WHERE ref=?", (row["ref"],))
        con.commit()
    ready = "approved" if approval else "new"
    for row in con.execute("SELECT * FROM queue WHERE status=? ORDER BY ts", (ready,)).fetchall():
        try:
            _publish(row)
        except Exception as e:  # noqa: BLE001
            print(f"  ! paylaşım hatası {row['ref']}: {e}")
            con.execute("UPDATE queue SET status='failed' WHERE ref=?", (row["ref"],)); con.commit()


# ---------- Komutlar ----------
def cmd_run() -> None:
    run_scan()
    prepare_quakes()
    prepare_instant()
    process_queue()


def cmd_daily() -> None:
    from bot import tts
    cfg = SETTINGS["daily"]
    cands = [s for s in top_stories(hours=26, limit=cfg["max_items"] * 2)
             if s["score"] >= cfg["min_score"] and s["publishers"] >= cfg["min_publishers"]]
    items = [(s["title"], sources_of(s["id"])) for s in cands]
    texts = writer.write_daily(items) if items else []     # TEK yapay zekâ çağrısı (+ değer puanları)
    for t, s in zip(texts, cands):
        t["category"] = s["category"]
    texts = [t for t in texts if worth_ok(t)][:cfg["max_items"]]
    if len(texts) < cfg["min_items"]:
        print(f"Günlük özet yapılmadı: sadece {len(texts)} değerli haber var."); return
    segs = video.daily_segments(texts)
    need = sum(len(s["tts"]) for s in segs)
    if need > tts.budget_left():
        print(f"Azure karakter bütçesi yetmiyor ({need} > {tts.budget_left()})"); return
    path, chars = video.render(segs, f"daily_{time.strftime('%Y%m%d')}")
    cap = "Dün Türkiye'de neler oldu? Öne çıkan gelişmeler:\n\n" + "\n".join(
        f"{i}. {t['headline']}" for i, t in enumerate(texts, 1)) + "\n\n#gündem #haber #türkiye #özet"
    enqueue(f"daily{time.strftime('%Y%m%d')}", "reel", cap, [str(path)], chars)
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
            "preview": cmd_preview}
    c = sys.argv[1] if len(sys.argv) > 1 else "run"
    if c not in cmds:
        print(__doc__); sys.exit(1)
    cmds[c]()
