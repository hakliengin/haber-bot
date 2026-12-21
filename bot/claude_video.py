"""GitHub'da Claude'un yaptığı animasyonlu videolar (kullanıcı 21.12): her sabah günlük özet + /video ile açıklamalı.

.github/workflows/claude-video.yml adımları (her biri: python -m bot.claude_video <adım>):
  hazirla : out/cv/haberler.json (özet: dünün haberleri veritabanından; açıklama: JOB girdisi), out/cv/gorev.txt
  [Claude]: out/cv/metin.txt, sahneler.json, aciklama.txt yazar, `python -m bot.anim out/cv --izgara` ile kontrol eder.
            Claude'un adımında hiçbir anahtar yok.
  foto    : sahnelerdeki kisi öğeleri için fotoğraf (Wikimedia) -> out/cv/foto/<ad>.jpg + kaynak satırları
  ses     : metni paragraf paragraf seslendirir -> ses.wav + kelimeler.json
  [render]: python -m bot.anim out/cv -> video.mp4
  gonder  : media dalına koyar, Telegram'a onaya yollar (ref v<kimlik>). Döngü /onay_v<kimlik> ile paylaşır.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from . import publish, tts
from .core import ROOT

OUT = ROOT / "out" / "cv"
TZ_OFFSET = 3                                       # Türkiye saati (UTC+3)
MAX_JOB = 12000


def _now_tr() -> datetime:
    return datetime.utcnow() + timedelta(hours=TZ_OFFSET)


# ---------- döngüden çağrılanlar ----------
def request(mode: str, kimlik: str, job: dict | None = None, not_: str = "") -> bool:
    """claude-video.yml'i başlatır (döngünün GITHUB_TOKEN'ı ile)."""
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not repo or not tok:
        print("  ! Claude video: GITHUB_REPOSITORY/GH_TOKEN yok"); return False
    text = json.dumps(job or {}, ensure_ascii=False)
    while job and len(text) > MAX_JOB and job.get("sources"):
        job["sources"].pop(); text = json.dumps(job, ensure_ascii=False)
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/claude-video.yml/dispatches",
                      headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"mode": mode, "kimlik": kimlik, "job": text, "not": not_[:1500]}},
                      timeout=30)
    print(f"  ~ Claude video istendi: {mode} {kimlik} ({r.status_code})")
    return r.status_code == 204


def fetch_ready(kimlik: str) -> dict | None:
    repo = os.environ.get("GITHUB_REPOSITORY")
    r = requests.get(f"https://raw.githubusercontent.com/{repo}/media/v{kimlik}.json", timeout=30)
    return r.json() if r.ok else None


# ---------- iş akışı adımları ----------
def _ozet_haberleri(dun) -> list[dict]:
    """O günün (TR) yazılmış haberleri: paylaşılan/onaylanan önce, sonra puana göre. Claude 4-5 tanesini seçer."""
    from .core import db
    from .scan import sources_of
    t0 = datetime(dun.year, dun.month, dun.day) - timedelta(hours=TZ_OFFSET)
    a, b = t0.timestamp(), (t0 + timedelta(days=1)).timestamp()
    rows = db().execute(
        """SELECT s.id, s.category, w.worth, w.data, q.status AS qs FROM stories s JOIN written w ON w.story=s.id
           LEFT JOIN queue q ON q.ref=s.id WHERE s.first_seen>=? AND s.first_seen<? AND w.worth IS NOT NULL""",
        (a, b)).fetchall()
    sira = {"posted": 0, "approved": 0, "waiting": 1, "new": 1}
    rows = sorted(rows, key=lambda r: (sira.get(r["qs"], 2), -(r["worth"] or 0)))
    out = []
    for r in rows[:18]:
        if r["qs"] == "rejected" or (r["worth"] or 0) < 6:
            continue
        w = json.loads(r["data"])
        out.append({"kategori": r["category"], "puan": r["worth"], "paylasildi": r["qs"] in ("posted", "approved"),
                    "baslik": w.get("headline"), "metin": w.get("detail") or w.get("body"), "kisi": w.get("subject", ""),
                    "kaynaklar": [{"yayinci": s["publisher"], "baslik": s["title"], "ozet": (s["summary"] or "")[:400]}
                                  for s in sources_of(r["id"])[:4]]})
    return out


def cmd_hazirla() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = os.environ.get("MODE") or "ozet"
    job = json.loads(os.environ.get("JOB") or "{}")
    if mode == "ozet":
        dun = datetime.strptime(job["gun"], "%Y-%m-%d").date() if job.get("gun") else (_now_tr() - timedelta(days=1)).date()
        kimlik = os.environ.get("KIMLIK") or f"ozet{dun:%Y%m%d}"
        haberler = _ozet_haberleri(dun)
        if len(haberler) < 3:
            publish.notify(f"Günlük özet videosu yapılmadı: {dun:%d.%m.%Y} için yeterli haber yok ({len(haberler)}).")
            raise SystemExit(1)
        bugun = _now_tr().date()
        gun_adi = "Bugün" if dun == bugun else "Dün" if dun == bugun - timedelta(days=1) else f"{dun:%d.%m.%Y} tarihinde"
        gorev = (f"GÜNLÜK ÖZET. Tarih: {dun:%d.%m.%Y}. Açılış cümlesi: \"{gun_adi} Türkiye'de ne oldu? N haberde "
                 f"özetliyoruz.\" Haberler haberler.json içinde, en önemliden aşağı doğru.")
    else:
        kimlik = os.environ["KIMLIK"]
        haberler = [{"baslik": job.get("headline"), "metin": job.get("detail") or job.get("body"),
                     "kisi": job.get("subject", ""), "kaynaklar": job.get("sources", [])}]
        gorev = "AÇIKLAMALI VİDEO. Tek haber, haberler.json içinde."
    not_ = os.environ.get("NOT", "").strip()
    if not_:
        gorev += f"\nKULLANICININ DÜZELTME NOTU (önceki videoya): {not_}"
    (OUT / "haberler.json").write_text(json.dumps(haberler, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "gorev.txt").write_text(gorev, encoding="utf-8")
    (OUT / "kimlik.txt").write_text(kimlik, encoding="utf-8")
    print(gorev, f"\n{len(haberler)} haber")


def _slug(s: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return re.sub(r"[^a-z0-9]+", "_", s.translate(tr).lower()).strip("_")


def cmd_foto() -> None:
    """Sahnelerdeki kişi kartları için fotoğraf. Bulunamazsa video kişi ikonuyla devam eder."""
    from . import photo
    V = json.loads((OUT / "sahneler.json").read_text(encoding="utf-8-sig"))
    (OUT / "foto").mkdir(exist_ok=True)
    kaynak = []
    for s in V["sahneler"]:
        for o in s.get("ogeler", []):
            if o.get("tip") != "kisi" or not o.get("ad"):
                continue
            o["foto"] = o.get("foto") or _slug(o["ad"])
            p = OUT / "foto" / f"{o['foto']}.jpg"
            if p.exists():
                continue
            try:
                r = photo.find(o.get("tam_ad") or o["ad"])
            except Exception as e:  # noqa: BLE001
                print(f"  ! fotoğraf {o['ad']}: {type(e).__name__}"); r = None
            if r:
                r["image"].convert("RGB").save(p, quality=90)
                if r.get("credit"):
                    kaynak.append(r["credit"])
            print(f"  foto {o['ad']}: {'var' if r else 'yok (ikon)'}")
    (OUT / "sahneler.json").write_text(json.dumps(V, ensure_ascii=False), encoding="utf-8")
    (OUT / "foto_kaynak.json").write_text(json.dumps(list(dict.fromkeys(kaynak)), ensure_ascii=False), encoding="utf-8")


def cmd_ses() -> None:
    """Paragraf paragraf seslendirir (kelime zamanı paragraf içinde paylaştırılır; tek parça okutmaktan doğru)."""
    metin = (OUT / "metin.txt").read_text(encoding="utf-8-sig")
    pars = [p.strip() for p in re.split(r"\n\s*\n", metin) if p.strip()]
    tmp = OUT / "_ses"; tmp.mkdir(exist_ok=True)
    K, wavs, t = [], [], 0.0
    ARA = 0.45                                       # paragraflar arası nefes
    for i, p in enumerate(pars):
        mp3, kel = tts.synth_words(_tts_metni(p), tmp / f"{i:02d}.mp3")
        d = tts.duration(mp3)
        orj = p.split()                              # kelimeler.json metin.txt'deki yazımla eşleşsin
        if len(orj) == len(kel):
            kel = [(a, b, w) for (a, b, _), w in zip(kel, orj)]
        K += [{"k": w, "b": round(t + a, 3), "s": round(t + b, 3)} for a, b, w in kel]
        wav = tmp / f"{i:02d}.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-af", f"apad,atrim=0:{d + ARA:.3f}",
                        "-ar", "48000", "-ac", "1", str(wav)], check=True)
        wavs.append(wav); t += d + ARA
    (tmp / "liste.txt").write_text("".join(f"file '{w.as_posix()}'\n" for w in wavs))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "liste.txt"),
                    "-af", "adelay=400|400", "-c:a", "pcm_s16le", str(OUT / "ses.wav")], check=True)
    K = [{**k, "b": k["b"] + 0.4, "s": k["s"] + 0.4} for k in K]
    (OUT / "kelimeler.json").write_text(json.dumps(K, ensure_ascii=False), encoding="utf-8")
    print(f"ses: {len(pars)} paragraf, {t:.1f} sn")


def _tts_metni(p: str) -> str:
    """Seslendirmeye giden metin: tırnak ve parantez okunmasın."""
    return re.sub(r"[\"“”()]", "", p)


def cmd_gonder() -> None:
    mode = os.environ.get("MODE") or "ozet"
    kf_ = OUT / "kimlik.txt"
    kimlik = kf_.read_text(encoding="utf-8").strip() if kf_.exists() else (os.environ.get("KIMLIK") or "bilinmiyor")
    video = OUT / "video.mp4"
    if not video.exists() or not (OUT / "aciklama.txt").exists():
        publish.notify(f"{'Günlük özet' if mode == 'ozet' else 'Açıklamalı'} video hazırlanamadı ({kimlik}). "
                       "GitHub'daki 'claude-video' işine bakılmalı.")
        raise SystemExit(1)
    cap = (OUT / "aciklama.txt").read_text(encoding="utf-8-sig").strip()
    kf = OUT / "foto_kaynak.json"
    kaynak = json.loads(kf.read_text(encoding="utf-8")) if kf.exists() else []
    if kaynak:
        cap += "\n\n" + "\n".join(kaynak)
    son = OUT / f"v{kimlik}.mp4"; video.rename(son)
    url = publish.upload_media([str(son)])[0]
    info = OUT / f"v{kimlik}.json"
    info.write_text(json.dumps({"url": url, "caption": cap, "ts": time.time()}, ensure_ascii=False), encoding="utf-8")
    publish.upload_media([str(info)])
    bas = "🎬 Günlük özet videosu" if mode == "ozet" else "🎬 Açıklamalı video"
    duz = (f"\n\nDüzeltmek için yaz: /duzelt_v{kimlik} ve notun\n(ör. /duzelt_v{kimlik} 2. haberi çıkar, efektleri kıs)")
    publish.ask_approval(f"v{kimlik}", f"{bas}\n\n{cap}{duz}", [str(son)])


if __name__ == "__main__":
    {"hazirla": cmd_hazirla, "foto": cmd_foto, "ses": cmd_ses, "gonder": cmd_gonder}[sys.argv[1]]()
