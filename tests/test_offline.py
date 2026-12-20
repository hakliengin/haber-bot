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
print("TEST GEÇTİ")
