"""Fiyat gecmisini duz metin olarak saklar (veri dali).  python -m fiyat.depo yukle|yaz <klasor>
urunler.tsv: kimlik + urun bilgisi · gun/<tarih>.tsv.gz: o gunun fiyatlari"""
import csv, datetime, gzip, hashlib, io, pathlib, sqlite3, sys
from .tara import DB, sema

ALAN = "url magaza ad foto cins tur ilk son".split()
kimlik = lambda u: hashlib.sha1(u.encode()).hexdigest()[:12]
AYAR = dict(delimiter="\t", lineterminator="\n")


def yaz(k):
    d = sema(sqlite3.connect(DB))
    (k / "gun").mkdir(parents=True, exist_ok=True)
    with open(k / "urunler.tsv", "w", encoding="utf8", newline="") as f:
        w = csv.writer(f, **AYAR)
        w.writerow(ALAN)
        w.writerows(d.execute(f"select {','.join(ALAN)} from urun order by magaza,url"))
    # Yalniz bugun yazilir: gecmis gunlerin dosyasina bir daha dokunulmaz.
    g = datetime.date.today().isoformat()
    s = io.StringIO()
    R = [(kimlik(u), f, e, x) for u, f, e, x in d.execute("select url,fiyat,eski,sart from fiyat where gun=?", (g,))]
    csv.writer(s, **AYAR).writerows(sorted(R, key=lambda r: r[0]))
    if R:
        (k / "gun" / f"{g}.tsv.gz").write_bytes(gzip.compress(s.getvalue().encode("utf8"), mtime=0))
    print("yazildi", g, len(R))


def yukle(k):
    DB.parent.mkdir(exist_ok=True)
    d, url = sema(sqlite3.connect(DB)), {}
    if (k / "urunler.tsv").exists():
        with open(k / "urunler.tsv", encoding="utf8", newline="") as f:
            for r in csv.DictReader(f, **AYAR):
                url[kimlik(r["url"])] = r["url"]
                d.execute("insert or replace into urun values(?,?,?,?,?,?,?,?)", [r[a] for a in ALAN])
    n = 0
    for p in sorted((k / "gun").glob("*.tsv.gz")):
        for r in csv.reader(io.StringIO(gzip.decompress(p.read_bytes()).decode("utf8")), **AYAR):
            if r[0] in url:
                d.execute("insert or replace into fiyat values(?,?,?,?,?)", (url[r[0]], p.name[:10], float(r[1]), float(r[2]) if r[2] else None, r[3]))
                n += 1
    d.commit()
    print("yuklendi", len(url), "urun", n, "fiyat")


if __name__ == "__main__":
    {"yaz": yaz, "yukle": yukle}[sys.argv[1]](pathlib.Path(sys.argv[2]))
