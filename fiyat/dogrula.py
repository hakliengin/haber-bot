"""Rastgele urunlerin kayitli fiyati urun sayfasinda geciyor mu?  python -m fiyat.dogrula [magaza basina adet]"""
import concurrent.futures as cf, html, re, sqlite3, sys, time
from .tara import DB, al


def yazim(f):
    tam, kr = divmod(round(f * 100), 100)
    n = f"{tam:,}".replace(",", ".")
    return {f"{n},{kr:02d}", f"{tam},{kr:02d}", f"{tam}.{kr:02d}"} | ({n, str(tam)} if not kr else {f"{tam}.{kr/10:.0f}"} if kr % 10 == 0 else set())


def bak(h, R):
    o = []
    for u, ad, f, e, s in R:
        time.sleep(1)
        c, b = al(u)
        b = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", b)))
        var = lambda x: any(re.search(r"(?<![\d.])" + re.escape(y) + r"(?![\d])", b) for y in yazim(x))
        o.append((c == 200 and var(f), c == 200 and (not e or var(e)), c, ad[:38], e, f, s))
    return h, o


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    d = sqlite3.connect(DB)
    H = [h for h, in d.execute("select distinct magaza from urun where magaza<>'www.bim.com.tr'") if not sys.argv[2:] or h in sys.argv[2:]]
    G = {h: d.execute("select url,ad,fiyat,eski,sart from urun join fiyat using(url) where magaza=? order by (eski is null), random() limit ?", (h, n)).fetchall() for h in H}
    d.close()
    with cf.ThreadPoolExecutor(30) as p:
        for h, o in p.map(lambda x: bak(*x), G.items()):
            print(f"{h:26} fiyat {sum(x[0] for x in o)}/{len(o)}  eski {sum(x[1] for x in o)}/{len(o)}", *[f"\n     ? {x[2:]}" for x in o if not (x[0] and x[1])])
