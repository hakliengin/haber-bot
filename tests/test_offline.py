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
assert not any("boşandı" in t for t in titles), "küçük sitenin tek haberi geçmemeli"
assert any("metrobüs" in t for t in titles), "AA gibi büyük kaynağın tek haberi geçmeli (kullanıcı 21.12)"
assert [r for r in rows if "faiz" in r["title"]][0]["publishers"] == 3

# Gerçek haberler aday olmalı, burç/tık tuzağı olmamalı
lim = core.SETTINGS["publish"]["min_score"]
for t in ["Van'da görevi başında rahatsızlanan asker şehit oldu", "Usta tiyatrocu hayatını kaybetti",
          "Galatasaray deplasmanda 2-1 kazandı", "Kayıp çocuk ormanda bulundu", "Yeni asgari ücret net 35 bin lira oldu"]:
    assert scan.score_story(t, 2, [2, 2], 0.5) >= lim, t
assert scan.score_story("Günlük burç yorumları: Bugün sizi neler bekliyor?", 2, [2, 2], 0.5) < lim

# Paylaşılmış olayın yeni gelişmesi ayrı haber olmalı, tekrarı olmamalı
A = lambda p, t, m: ({"publisher": p, "tier": 2}, [E(t, "", m)])
scan.ingest([A("NTV", "Samsun'da kaybolan 5 yaşındaki Ali aranıyor", 60), A("Sözcü", "Samsun'da kaybolan 5 yaşındaki Ali için arama", 58)])
scan.cluster(); core.db().execute("UPDATE stories SET status='queued' WHERE title LIKE '%Ali%'").connection.commit()
scan.ingest([A("AA", "Samsun'da kaybolan 5 yaşındaki Ali bulundu", 5), A("TRT Haber", "Samsun'da kaybolan 5 yaşındaki Ali sağ bulundu", 4),
             A("Milliyet", "Samsun'da kaybolan 5 yaşındaki Ali aranıyor", 3)])
scan.cluster(); scan.cluster()
ali = [r for r in scan.top_stories(24, 50, only_new=True) if "Ali" in r["title"]]
assert len(ali) == 1 and "bulundu" in ali[0]["title"] and ali[0]["publishers"] == 2, [tuple(r) for r in ali]
assert not scan.already_covered(ali[0]["title"]) and scan.already_covered("Samsun'da kaybolan 5 yaşındaki Ali aranıyor")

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


# Günlük özet: aynı olayın farklı haberleri tek madde, farklı olaylar ayrı kalmalı
from main import same_event_groups
_g = same_event_groups([{"title": t} for t in [
    "Pençe-Kilit bölgesinde 1 asker şehit oldu", "MSB'den şehit asker için başsağlığı mesajı",
    "Van'da 4,8 büyüklüğünde deprem", "AFAD: Van depreminde hasar tespiti sürüyor",
    "Ankara'da trafik kazası: 2 kişi hayatını kaybetti", "İstanbul'da zincirleme kaza: 3 kişi hayatını kaybetti"]])
assert [len(g) for g in _g] == [2, 2, 1, 1], [[x["title"] for x in g] for g in _g]
print("aynı olay birleştirme: tamam")
