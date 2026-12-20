"""İnternetsiz test: aynı olayı anlatan haberler gruplanıyor ve doğrulanıyor mu?"""
import os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import bot.core as core
core.DATA = __import__("pathlib").Path(tempfile.mkdtemp())
from bot import scan

def E(title, summary="", mins_ago=30):
    t = time.gmtime(time.time() - mins_ago * 60)
    return {"title": title, "summary": summary, "link": "x/" + title, "published_parsed": t}

parsed = [
 ({"publisher": "AA", "tier": 1}, [E("Merkez Bankası politika faizini yüzde 2,5 puan indirdi", "PPK faizi düşürdü."),
                                  E("İstanbul'da metrobüs kazası: 3 yaralı")]),
 ({"publisher": "NTV", "tier": 2}, [E("SON DAKİKA: Merkez Bankası faiz kararını açıkladı! Politika faizi yüzde 2,5 puan indirildi")]),
 ({"publisher": "Sözcü", "tier": 2}, [E("Merkez Bankası faizi 2,5 puan indirdi"), E("Ünlü oyuncu boşandı")]),
 ({"publisher": "TRT Haber", "tier": 1}, [E("Ankara'da yoğun kar: okullar tatil edildi")]),
 ({"publisher": "Habertürk", "tier": 2}, [E("Ankara'da okullar kar nedeniyle tatil edildi")]),
]
scan.ingest(parsed); scan.cluster()
rows = scan.top_stories(24, 10)
for r in rows:
    print(f"{r['score']:5.1f} [{r['category']}] {r['publishers']} kaynak  {r['title']}")
titles = [r["title"] for r in rows]
assert any("faiz" in t for t in titles), "faiz haberi doğrulanmalıydı"
assert any("tatil" in t for t in titles), "kar tatili doğrulanmalıydı"
assert not any("boşandı" in t or "metrobüs" in t for t in titles), "tek kaynaklı haber geçmemeli"
assert [r for r in rows if "faiz" in r["title"]][0]["publishers"] == 3

# Şehit ve ölümlü yangın haberi eşiği geçmeli; köprü adı şehit haberi sayılmamalı
lim = core.SETTINGS["publish"]["instant_min_score"]
assert scan.score_story("Van'da görevi başında rahatsızlanan asker şehit oldu", 3, [1, 2, 2], 0.5) >= lim
assert scan.score_story("Evde çıkan yangında anne ile iki kızı hayatını kaybetti", 4, [2, 2, 3, 3], 0.5) >= lim
assert scan.score_story("15 Temmuz Şehitler Köprüsü'nde otomobil arızası", 3, [2, 2, 2], 0.5) < lim

# Türkiye'yi ilgilendiren dış gelişme tanınmalı; ilgisiz dış haber ve iç haber tanınmamalı
ta = scan.turkey_abroad
assert ta(["Doğu Akdeniz zirvesi Atina'da toplandı"], [""])
assert ta(["AB ile gümrük anlaşmasında yeni dönem"], ["Karar Türkiye'nin otomotiv ihracatını etkileyecek."])
assert ta(["ABD'den savunma sanayisine yaptırım kararı"], ["Ankara karara tepki gösterdi."])
assert not ta(["Çin ile Japonya arasında ticaret anlaşması"], ["Taraflar Tokyo'da bir araya geldi."])
assert not ta(["Ablasını ziyaret etti, anlaşma sağlandı"], ["Ankara'da yaşandı."]), "'ab' kelime içinde eşleşmemeli"

# Gemini cevabı liste, kod bloğu ya da fazladan metinle gelse de okunmalı; bozuksa puan None olmalı
from bot import writer
real, good = writer._gemini, '{"worth": 9, "headline": "Başlık", "body": "Detay."}'
for raw, worth in [(good, 9), (f"[{good}]", 9), (f"```json\n{good}\n```", 9), (good + "\nek", 9),
                   ('{"worth": 3, "headline": "", "body": ""}', 1), ("bozuk", None), ('{"worth": 9, "he', None)]:
    writer._gemini = lambda *a, raw=raw: raw
    assert writer.write_story("Kaynak başlığı", [])["worth"] == worth, raw
writer._gemini = real

# İlk model 503 verirse yedek modele geçmeli
from types import SimpleNamespace as NS
calls = []
def fake_post(url, **kw):
    calls.append(url)
    ok = {"candidates": [{"content": {"parts": [{"text": good}]}}]}
    return NS(status_code=503 if len(calls) == 1 else 200, text="yoğun", json=lambda: ok)
os.environ["GEMINI_API_KEY"] = "test"
real_post, writer.requests.post = writer.requests.post, fake_post
assert writer.write_story("x", [])["worth"] == 9 and len(calls) == 2 and calls[0] != calls[1]
writer.requests.post = real_post; del os.environ["GEMINI_API_KEY"]

# Haber tek görselde olmalı; uzun metin alt bilgiye taşmadan sığmalı
from PIL import Image
from bot import design
design.OUT = core.DATA
long_h = "Cumhurbaşkanlığı kararnamesiyle emekli maaşlarına yüzde on beş ek artış yapıldı"
for ph in (None, Image.new("RGB", (800, 1200), "white")):
    files = design.news_card("uzun", "ekonomi", long_h, ("Düzenleme ocak ayında yürürlüğe girecek. " * 8).strip(),
                             [], photo=ph)
    assert len(files) == 1, "haber tek görselde kalmalı"
    img = Image.open(files[0]).convert("RGB")
    assert img.size == (1080, 1350)
    assert all(max(img.getpixel((x, y))) < 60 for x in range(0, 1080, 4) for y in range(1205, 1228)), "metin taştı"
print("TEST GEÇTİ")
