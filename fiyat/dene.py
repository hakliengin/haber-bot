"""Okuyuculari canli birer sayfada dener."""
import re,sys,concurrent.futures as cf
from . import oku
from .tara import al
U=[("trendyol","https://www.trendyol.com/erkek-parfum-x-g2-c86"),("n11","https://www.n11.com/parfum-ve-deodorant"),("gratis","https://www.gratis.com/parfum-deodorant/parfum-c-50401"),("shopify","https://www.ramsey.com.tr/products.json?limit=250"),("shopify","https://www.eveshop.com.tr/products.json?limit=250"),("bim","https://www.bim.com.tr/Categories/100/aktuel-urunler.aspx"),("koton","https://www.koton.com/erkek-mont/"),("rossmann","https://www.rossmann.com.tr/kisisel-bakim/erkek-parfum")]+[("genel",u) for u in """https://www.instreet.com.tr/erkek https://www.superstep.com.tr/erkek-ayakkabi/ https://www.barcin.com/erkek/ https://www.hummel.com.tr/outlet/erkek https://www.saatvesaat.com.tr/erkek-saat https://www.boyner.com.tr/erkek-pantolon-x-g3730-c23896593 https://www.mavi.com/erkek/jean/c/2 https://tr.puma.com/outlet/erkek.html https://www.korayspor.com/erkek-indirimli-urunler/ https://www.sneaksup.com/sezon-sonu-indirimi-erkek https://www.flo.com.tr/bot https://www.avva.com.tr/erkek-mont https://www.network.com.tr/erkek-gomlek-cesitleri-710 https://www.beymen.com/tr/erkek-ayakkabi-10011""".split()]
def f(x):
    o,u=x; c,b=al(u)
    try: P=list(getattr(oku,o)(b,u)) if b else []
    except Exception as e: return f"{o:8} {u[12:60]} HATA {type(e).__name__} {e}"
    T=[p for p in P if p["fiyat"]]; I=[p for p in T if p["eski"] and p["eski"]>p["fiyat"]*1.01]; q=(I or T or [{}])[0]
    return f"{o:8} {u[12:58]:46} {c} urun={len(T):3} indirimli={len(I):3} tekil={len({p['url'] for p in T}):3} | {str(q.get('ad'))[:42]} | {q.get('eski')}>{q.get('fiyat')} {q.get('sart','')[:22]} foto={'+' if q.get('foto') else '-'}"
with cf.ThreadPoolExecutor(12) as p: print("\n".join(p.map(f,U)))
