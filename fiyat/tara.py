"""Magazalari gezer, urunlerin gunluk fiyatini data/fiyat.db icine yazar.  python -m fiyat.tara [sayfa_siniri]"""
import collections, concurrent.futures as cf, datetime, gzip, html, pathlib, re, sqlite3, sys, time, urllib.error, urllib.request, urllib.robotparser
from urllib.parse import quote, urljoin, urlparse
from . import oku

UA = "Mozilla/5.0 (compatible; FiyatBot/0.1)"
DB = pathlib.Path(__file__).parent.parent / "data" / "fiyat.db"
# magaza: (okuyucu, elle verilen ek sayfalar)
ERKEK_MAGAZA = {"www.ramsey.com.tr", "www.kigili.com", "www.tudors.com", "www.dsdamat.com", "www.avva.com.tr", "www.hatemoglu.com"}
MAGAZA = {
    "www.trendyol.com": ("trendyol", []), "www.n11.com": ("n11", []), "www.gratis.com": ("gratis", []), "www.rossmann.com.tr": ("rossmann", []),
    "www.koton.com": ("koton", []), "www.bim.com.tr": ("bim", ["/Categories/100/aktuel-urunler.aspx"]),
    **{h: ("shopify", [f"/products.json?limit=250&page={i}" for i in range(1, 13)]) for h in ("www.ramsey.com.tr", "www.lesbenjamins.com", "www.kigili.com", "www.eveshop.com.tr")},
    **{h: ("genel", []) for h in """www.boyner.com.tr www.beymen.com www.flo.com.tr www.instreet.com.tr www.superstep.com.tr www.sneaksup.com tr.puma.com
    www.hummel.com.tr www.barcin.com www.korayspor.com www.network.com.tr www.mavi.com www.saatvesaat.com.tr www.avva.com.tr www.colins.com.tr www.ltbjeans.com
    www.sportive.com.tr www.jackjones.com.tr www.tudors.com www.dsdamat.com www.hatemoglu.com www.loft.com.tr www.thedad.com.tr www.altinyildizclassics.com www.lcw.com""".split()},
}
GIYSI = r"g[oö]mlek|pantolon|jean|\bmont\b|montu|kaban|ceket|kazak|h[iı]rka|sweat|ti[sş][oö]rt|t-?shirt|elbise|\betek|bluz|e[sş]ofman|yelek|atlet\b|gecelik|pijama|\b(?:pant|dress|skirt|hoodie|jacket)\b"
TUR = [("parfum", r"parf[uü]m|\bed[pt]\b|kolonya|body-?mist"), ("bakim", r"deodorant|roll-?on|du[sş][- ]?jel|[sş]ampuan|sabun|krem|bak[iı]m|makyaj|ruj|maskara|serum|t[iı]ra[sş]|losyon|di[sş][- ](?:macun|f[iı]r)"),
       ("temizlik", r"deterjan|temizlik|temizley|yumu[sş]at[iı]c|bula[sş][iı]k|[cç]ama[sş][iı]r[- ](?:su|deter)|ka[gğ][iı]t[- ]havlu|tuvalet"),
       ("ayakkabi", r"ayakkab|sneaker|\bbot\b|botu|botlar|[cç]izme|terlik|sandalet|loafer|makosen|babet|topuklu"),
       ("aksesuar", r"aksesuar|saat|[cç]anta|kemer|c[uü]zdan|g[oö]zl[uü]k|[sş]apka|bere|atk[iı]|kolye|bileklik|k[uü]pe|y[uü]z[uü]k|kravat|eldiven|\bsal\b|\btak[iı]"),
       ("ev", r"mutfak|tencere|\btava|nevresim|\bev[- ]|ev-?gere|banyo|havlu|hal[iı]|mobilya|ayd[iı]nlat|sofra|kahve(?!reng)|s[uü]p[uü]rge|blender|airfryer|h[iı]rdavat|matkap|yap[iı]-market"),
       ("giyim", r"giyim|gomlek|g[oö]mlek|pantolon|jean|mont|kaban|ceket|kazak|h[iı]rka|sweat|ti[sş][oö]rt|t-?shirt|elbise|etek|bluz|e[sş]ofman|polo|tak[iı]m|yelek|triko|ta[iy]t|[sş]ort|trenc?[ck]|outdoor")]
HARIC = r"[cç]ocuk|bebek|k[iı]z-|kids|blog|marka-|/markalar|hesab|login|giri[sş]|sepet|favori|iletisim|sozlesme|kvkk|cerez|magazalar|yardim|kurumsal|/pages/|hediye-kart"


def al(u, n=45_000_000):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "tr", "Accept-Encoding": "gzip", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(r, timeout=25) as f:
            b = f.read(n)
            return f.status, (gzip.decompress(b) if f.headers.get("Content-Encoding") == "gzip" else b).decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return type(e).__name__, ""


def cinsi(s):
    s = s.lower()
    e, k = re.search(r"erkek|/men\b|\bmen\b", s), re.search(r"kad[iı]n|women|bayan", s)
    return "unisex" if "unisex" in s or (e and k) else "erkek" if e else "kadin" if k else ""


def turu(s):
    s = re.sub(r"\bi̇", "i", s.lower())
    if re.search(r"ayakkab|sneaker|\bbotu?\b|terlik|[cç]izme", s):
        return "ayakkabi"
    if re.search(GIYSI, s):
        return "giyim"
    return next((t for t, r in TUR if re.search(r, s)), "")


def sayfalar(h, ana, izin, sinir):
    """Menudeki kategorileri cins+ture gore kumeler, her kumeden sirayla alir."""
    kume = collections.OrderedDict()
    for a in re.findall(r'href=["\']([^"\'#]+)', ana):
        u = quote(urljoin(f"https://{h}/", html.unescape(a)).split("?")[0], safe=":/%")
        y = urlparse(u).path
        if urlparse(u).netloc != h or len(y) < 4 or re.search(HARIC, y, re.I) or re.search(r"\.(css|js|png|jpe?g|svg|ico|woff2?|xml|json|webp|pdf)$|-p-\d|/urun/", y) or not izin(u):
            continue
        c, t = cinsi(y), turu(y.replace("/", " / "))
        ind = "ind" if re.search(r"indirim|outlet|sezon-sonu|sale|firsat", y, re.I) else ""
        if c or t or ind:
            kume.setdefault((c, t, ind), [])
            if u not in kume[(c, t, ind)]:
                kume[(c, t, ind)].append(u)
    sira, i = [], 0
    while len(sira) < sinir and any(len(v) > i for v in kume.values()):
        sira += [v[i] for v in sorted(kume.values(), key=len) if len(v) > i and v[i] not in sira]
        i += 1
    return sira[:sinir]


def magaza(h, sinir):
    okuyucu, ek = MAGAZA[h]
    kok, t0, urun, hata = f"https://{h}", time.time(), {}, collections.Counter()
    c, rt = al(kok + "/robots.txt", 500_000)
    if c not in (200, 404):
        return h, {}, 0, f"robots {c}", time.time() - t0
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(rt.splitlines())
    izin = lambda u: rp.can_fetch("FiyatBot", u)
    liste = [kok + e for e in ek]
    if okuyucu != "shopify":
        c, ana = al(kok + "/")
        if c != 200:
            hata[f"ana {c}"] += 1
        if h == "www.bim.com.tr":
            liste += [urljoin(kok, html.unescape(x)) for x in dict.fromkeys(re.findall(r'href="([^"]*Bim_AktuelTarihKey=\d+[^"]*)"', ana))][:6]
        else:
            liste += sayfalar(h, ana, izin, sinir)
    n = 0
    for u in liste:
        if not izin(u):
            hata["izin yok"] += 1
            continue
        time.sleep(1)
        c, b = al(u)
        n += 1
        if c in (403, 429):
            hata[c] += 1
            break  # kapi kapandi: zorlamayiz
        if not b:
            hata[c] += 1
            continue
        try:
            P = list(getattr(oku, okuyucu)(b, u))
        except Exception as e:
            hata[type(e).__name__] += 1
            continue
        if okuyucu == "shopify" and not P:
            break
        for p in P:
            if not p["fiyat"] or not p["ad"] or p["fiyat"] < 1:
                continue
            tip = p.pop("tip", "")
            yol = "" if okuyucu == "shopify" else urlparse(u).path.replace("/", " / ")
            p["cins"] = cinsi(p["ad"]) or cinsi(tip) or cinsi(yol) or ("erkek" if h in ERKEK_MAGAZA else "")
            p["tur"] = "aktuel" if h == "www.bim.com.tr" else turu(p["ad"]) or turu(tip) or turu(yol) or "diger"
            if not p["eski"] or p["eski"] <= p["fiyat"] or p["eski"] > p["fiyat"] * 12:
                p["eski"] = None
            urun.setdefault(p["url"], p)
    return h, urun, n, ", ".join(f"{k}x{v}" for k, v in hata.items()), time.time() - t0


def sema(d):
    d.executescript("""create table if not exists urun(url text primary key, magaza text, ad text, foto text, cins text, tur text, ilk text, son text);
    create table if not exists fiyat(url text, gun text, fiyat real, eski real, sart text, primary key(url,gun)) without rowid;
    create index if not exists i1 on urun(tur,cins);""")
    return d


def main(sinir=40, yalniz=()):
    DB.parent.mkdir(exist_ok=True)
    d = sqlite3.connect(DB)
    sema(d)
    gun, top = datetime.date.today().isoformat(), 0
    with cf.ThreadPoolExecutor(12) as ex:
        for f in cf.as_completed([ex.submit(magaza, h, sinir) for h in MAGAZA if not yalniz or h in yalniz]):
            h, U, n, hata, sn = f.result()
            for u, p in U.items():
                d.execute("insert into urun values(?,?,?,?,?,?,?,?) on conflict(url) do update set ad=excluded.ad,foto=excluded.foto,cins=excluded.cins,tur=excluded.tur,son=excluded.son", (u, h, p["ad"], p["foto"], p["cins"], p["tur"], gun, gun))
                d.execute("insert into fiyat values(?,?,?,?,?) on conflict(url,gun) do update set fiyat=min(fiyat,excluded.fiyat),eski=excluded.eski,sart=excluded.sart", (u, gun, p["fiyat"], p["eski"], p["sart"]))
            d.commit()
            top += len(U)
            print(f"{h:30} sayfa={n:3} urun={len(U):5} indirimli={sum(bool(p['eski']) for p in U.values()):5} {sn:5.0f}sn {hata}", flush=True)
    print("TOPLAM", top)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40, sys.argv[2:])
