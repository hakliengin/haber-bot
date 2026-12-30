"""Sayfadan urun okur. Her okuyucu [{ad,url,foto,fiyat,eski,sart}] dondurur; fiyat TL."""
import html, json, re
from urllib.parse import urljoin, urlparse
from lxml import html as LH

FIYAT = re.compile(r"^(?:₺|TL)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:TL|₺)?$", re.I)
KURUS = re.compile(r"TL|₺", re.I)


def sayi(s):
    if isinstance(s, (int, float)):
        return float(s) or None
    m = FIYAT.match(re.sub(r"\s+", "", str(s or "")))
    return float(m[1].replace(".", "") + "." + (m[2] or "0")) if m else None


def _nesneler(metin, anahtar):
    """Gomulu JSON icinde `anahtar` ile baslayan nesneleri tek tek cozer."""
    dec = json.JSONDecoder()
    for m in re.finditer(anahtar, metin):
        try:
            yield dec.raw_decode(metin, m.start())[0]
        except ValueError:
            continue


def trendyol(b, base):
    # Kart nesnesi "singlePrice" ve "productUrl" tasir; basini geriye dogru ararim.
    dec, son = json.JSONDecoder(), 0
    for m in re.finditer(r'"singlePrice":\{', b):
        i = m.start()
        for _ in range(6):
            i = b.rfind("{", son, i)
            if i < 0:
                break
            try:
                p, uz = dec.raw_decode(b, i)
            except ValueError:
                continue
            if "productUrl" in p and "singlePrice" in p:
                son, s = i + 1, p["singlePrice"]
                et = [e.get("name", "") for e in p.get("priceLabels") or [] if e.get("type") != 4]
                yield dict(ad=f'{p.get("brand","")} {p.get("title") or p.get("name","")}'.strip(), url=urljoin(base, p["productUrl"].split("?")[0]),
                           foto=p.get("imgUrl"), fiyat=s.get("salePriceNumeric"), eski=s.get("strikethroughPriceNumeric"), sart="; ".join(et))
                break


def n11(b, base):
    dec, son = json.JSONDecoder(), 0
    for m in re.finditer(r'"instantDiscountPrice":', b):
        i = m.start()
        for _ in range(12):
            i = b.rfind("{", son, i)
            if i < 0:
                break
            try:
                p, _u = dec.raw_decode(b, i)
            except ValueError:
                continue
            if "title" in p and "url" in p:
                son = i + 1
                f = sayi(p.get("instantDiscountPrice")) or sayi(p.get("priceStr"))
                o = next((sayi(p.get(k)) for k in ("oldPriceStr", "oldPrice", "listPriceStr", "displayPriceStr") if sayi(p.get(k))), None)
                y = re.search(r"\d+", str(p.get("instantDiscountPercentage") or ""))
                if not o and y and 0 < int(y[0]) < 95 and f:
                    o = round(f / (1 - int(y[0]) / 100), 0)
                a = (p.get("finalPriceAreaDTO") or {}).get("mobileWebPriceBadge") or ""
                im = (p.get("imagePathList") or [None])[0]
                yield dict(ad=p["title"], url=urljoin(base, p["url"].split("?")[0]), foto=im and im.replace("{0}", "450"), fiyat=f, eski=o, sart=a)
                break


def gratis(b, base):
    t = b.replace('\\"', '"').replace("\\\\u", "\\u")
    for m in re.finditer(r'"prices":\{', t):
        try:
            p = json.JSONDecoder().raw_decode(t, m.start() + 9)[0]
        except ValueError:
            continue
        k = t[m.start():m.start() + 9000]
        nxt = k.find('"prices":{', 10)
        k = k if nxt < 0 else k[:nxt]
        ad, u, im = (re.search(r, k) for r in (r'"displayName":"([^"]+)"', r'"shareLink":"([^"]+)"', r'"fileUrl":"([^"]+)"'))
        if ad and u:
            nor, ind = (p.get("normalPrice") or 0) / 100, (p.get("discountedPrice") or 0) / 100
            yield dict(ad=ad[1], url=u[1], foto=im and im[1], fiyat=ind or nor, eski=nor, sart=p.get("discountedText", "") if ind < nor else "")


def shopify(b, base):
    kok = "https://" + urlparse(base).netloc
    for p in json.loads(b).get("products", []):
        v = [x for x in p.get("variants", []) if x.get("available")]
        if v and p.get("images"):
            v = min(v, key=lambda x: float(x["price"]))
            yield dict(ad=p["title"], url=f'{kok}/products/{p["handle"]}', foto=p["images"][0]["src"], fiyat=float(v["price"]),
                       eski=float(v.get("compare_at_price") or 0), sart="", tip=f'{p.get("product_type","")} {p["handle"]} {" ".join(p.get("tags") or [])}')


def genel(b, base):
    """Fiyat yazan dugumden yukari cikip tek urun baglantili karti bulur."""
    kok = LH.fromstring(re.sub(r"<(script|style|svg|template|noscript)\b.*?</\1>", " ", b, flags=re.S | re.I) or "<p/>")
    kart, host = {}, urlparse(base).netloc
    for e in kok.iter():
        if not isinstance(e.tag, str) or e.tag in ("body", "html", "option") or len(e) > 5:
            continue
        kendi = re.sub(r"\s+", "", (e.text or "") + "".join(c.tail or "" for c in e))
        if not re.search(r"\d", kendi):
            continue
        t = kendi if sayi(kendi) and KURUS.search(kendi) else re.sub(r"\s+", "", e.text_content()[:60])
        if len(t) > 22 or not KURUS.search(t) or sayi(t) is None:
            continue
        ust = e.getparent()
        if ust is not None and re.search(r"kupon|üzeri|taksit|kargo", ust.text_content()[:200], re.I):
            continue
        k, iyi = e, None
        for _ in range(12):
            k = k.getparent()
            if k is None or k.tag in ("body", "html"):
                break
            L = {urljoin(base, a.get("href")).split("?")[0].split("#")[0] for a in ([k] if k.tag == "a" else []) + k.findall(".//a[@href]") if not a.get("href", "").startswith(("javascript", "#", "tel", "mailto"))}
            L = {u for u in L if urlparse(u).netloc == host and u.rstrip("/") != base.split("?")[0].rstrip("/")}
            if L and k.find(".//img") is not None:
                iyi = (k, L)
                break
        if not iyi:
            continue
        sinif = " ".join(filter(None, (e.get("class"), ust is not None and ust.get("class") or "", ust is not None and ust.getparent() is not None and ust.getparent().get("class") or "")))
        ustu = e.tag in ("del", "s") or (ust is not None and ust.tag in ("del", "s")) or re.search(r"line-through|\bold|old-|-old|eski|cross|secondprice|strike", sinif, re.I)
        kart.setdefault(id(iyi[0]), [iyi[0], iyi[1], [], []])[3 if ustu else 2].append(sayi(t))
    for k, L, yeni, eski in kart.values():
        if len(L) > 8 or not (yeni or eski):
            continue
        im = [(i.get("alt") or "", i.get("data-src") or i.get("src") or "") for i in k.iter("img")]
        im = [(a, s) for a, s in im if not re.search(r"\.svg|icon|badge|data:image", s)] or im
        u = max(L, key=len)
        ad = next((a.get("title") for a in k.iter("a") if a.get("title") and not re.search("favori|sepet|incele", a.get("title"), re.I)), "")
        if len(ad) < 12:
            alt = max((a for a, _ in im), key=len, default="")
            ad = alt if len(alt) > len(ad) and " " in alt else ad
        ad = ad or max((x.text_content().strip() for x in k.iter("h2", "h3", "h4") if x.text_content().strip()), key=len, default="") or max((a for a, _ in im), key=len, default="")
        ad = re.sub(r"\s+", " ", html.unescape(ad)).strip()
        if not ad:
            ad = urlparse(u).path.strip("/").split("/")[-1].replace("-", " ")
        # "X TL kazanciniz" tutari fiyat degildir: iki fiyatin farkiysa at (kucuk olan elenir, temkinli).
        hep = set(yeni + eski)
        fark = {v for v in hep for a in hep for c in hep if a > c > v and abs(a - c - v) < 0.6}
        hep -= fark
        f = min([v for v in yeni if v not in fark] or hep)
        sart = "Sepette" if re.search(r"sepette", k.text_content(), re.I) else "Kart" if re.search(r"kart(?:ı|ınla|\s*\+|\s*ile)", k.text_content(), re.I) else ""
        yield dict(ad=ad[:140], url=u, foto=urljoin(base, im[0][1]) if im and im[0][1] else None, fiyat=f, eski=max(hep), sart=sart)


def bim(b, base):
    for k in LH.fromstring(b).xpath('//div[contains(concat(" ",@class," ")," product ")]'):
        q = k.xpath('.//*[contains(@class,"quantify")]')
        a = k.xpath('.//a[contains(@href,"/aktuel")]/@href')
        if not q or not a:
            continue
        tam = lambda x: re.sub(r"\s+", "", x.text_content()).strip(",")
        kr = k.xpath('.//*[contains(@class,"kusurArea")]//*[contains(@class,"number")]')
        f = [sayi(f"{tam(x)},{tam(kr[i])[:2] if i < len(kr) and tam(kr[i])[:2].isdigit() else 0}") for i, x in enumerate(q)]
        f = [x for x in f if x]
        if f:
            ad = " ".join(re.sub(r"\s+", " ", x.text_content()).strip() for x in k.xpath('.//h2'))
            gr = " ".join(re.sub(r"\s+", " ", x.text_content()).strip(" •") for x in k.xpath('.//*[@class="gramajadet"]'))
            im = (k.xpath(".//img/@xsrc") or k.xpath(".//img/@src") or [None])[0]
            yield dict(ad=f"{ad} {gr}".strip(), url=urljoin(base, a[0]), foto=im, fiyat=min(f), eski=max(f), sart="")


def koton(b, base):
    for m in re.finditer(r'js-insider-product"[^>]*>\s*(\{.*?\})\s*</div>', b, re.S):
        try:
            p = json.loads(html.unescape(m[1]), strict=False)
        except ValueError:
            continue
        yield dict(ad=f'{p["name"]} {p.get("color","")}'.strip(), url=p["url"], foto=p.get("product_image_url"), fiyat=float(p["unit_sale_price"]), eski=float(p["unit_price"]), sart="")


def rossmann(b, base):
    for m in re.finditer(r'"url_key":"([^"]+)"', b):
        k = b[m.start():m.start() + 5000]
        f = {n: float(v) for n, v in re.findall(r'"(crm_price|price|special_price)":"?([\d.]+)', k)[:3]}
        ad = re.findall(r'\\u0022name\\u0022:\\u0022(.*?)\\u0022', k.split('"cmp_100_price"')[0])
        im = re.search(r'"additional_images":"([^",]+)', k)
        if ad and f.get("price"):
            crm, sp = f.get("crm_price") or 0, f.get("special_price") or f["price"]
            kart = 0 < crm < sp
            yield dict(ad=json.loads(f'"{ad[-1]}"').replace("\\/", "/"), url=urljoin(base, "/" + m[1]), foto=im and "https://www.rossmann.com.tr/media/catalog/product" + im[1].replace("\\/", "/"),
                       fiyat=crm if kart else sp, eski=f["price"], sart="Kartla" if kart else "")
