"""Kanal asistanı (kullanıcı 22.12.2026): 3 kanal (spor, tarih, bilgi) için konu ve rakip takibi.

gunluk   : rakiplerde patlayan videolar + Gemini'nin videoyu izleyip yaptığı analiz + gündemden fırsat -> Telegram
haftalik : her kanal için o haftanın konu planı (istenen biçimde) -> Telegram
hepsi    : gunluk; pazartesiyse haftalik da (GitHub zamanlayıcısı bunu çalıştırır)

Claude kotası harcamaz: veri yt-dlp + RSS, yorum Gemini (ücretsiz), mesaj Telegram.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import statistics
import sys
import time
import urllib.parse
from pathlib import Path

import feedparser
import requests
import yaml
import yt_dlp

KOK = Path(__file__).resolve().parent
AYAR = yaml.safe_load((KOK / "ayar.yaml").read_text(encoding="utf-8"))
VERI = KOK.parent / "data" / "asistan.json"
BUGUN = dt.date.today()
MODELLER = ["gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-3.1-flash-lite"]


# ---------------------------------------------------------------- ortak
def oku() -> dict:
    try:
        return json.loads(VERI.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"gorulen": {}, "patlayan": [], "analiz": [], "gundem": []}


def yaz(d: dict) -> None:
    sinir = (BUGUN - dt.timedelta(days=21)).isoformat()   # 3 haftadan eskisi silinir
    for k in ("patlayan", "analiz", "gundem"):
        d[k] = [x for x in d.get(k, []) if x.get("tarih", "") >= sinir]
    d["gorulen"] = {k: v for k, v in d.get("gorulen", {}).items() if v >= sinir}
    VERI.parent.mkdir(exist_ok=True)
    VERI.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def gemini(parcalar: list, json_mu: bool = False, deneme: int = 3) -> str | None:
    """Ücretsiz Gemini; yoğunlukta (503) diğer modele geçer, sonra bekleyip tekrar dener."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("  ! GEMINI_API_KEY yok")
        return None
    govde = {"contents": [{"parts": parcalar}],
             "generationConfig": {"temperature": 0.7, **({"responseMimeType": "application/json"} if json_mu else {})}}
    for tur in range(deneme):
        for m in MODELLER:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                  headers={"x-goog-api-key": key}, json=govde, timeout=300)
                if r.ok:
                    return r.json()["candidates"][0]["content"]["parts"][0]["text"]
                print(f"  ! Gemini {m} {r.status_code}: {r.text[:120]}")
            except Exception as e:  # noqa: BLE001
                print(f"  ! Gemini {m}: {type(e).__name__}")
        time.sleep(60 * (tur + 1))
    return None


def telegram(metin: str) -> None:
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("----- TELEGRAM (anahtar yok, ekrana) -----\n" + metin)
        return
    parca = ""
    for satir in metin.split("\n"):                      # Telegram sınırı 4096: satır bölmeden parçala
        if len(parca) + len(satir) > 3800:
            _gonder(tok, chat, parca); parca = ""
        parca += satir + "\n"
    if parca.strip():
        _gonder(tok, chat, parca)


def _gonder(tok: str, chat: str, metin: str) -> None:
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": metin, "disable_web_page_preview": "true"}, timeout=30)
        if not r.ok:
            print(f"  ! Telegram {r.status_code}: {r.text[:150]}")
    except Exception as e:  # noqa: BLE001
        print(f"  ! Telegram: {e}")


def sayi(n: int) -> str:
    return f"{n/1e6:.1f} Mn".replace(".", ",") if n >= 1e6 else f"{n/1e3:.0f} B" if n >= 1e3 else str(n)


# ---------------------------------------------------------------- YouTube
class _Sessiz:
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m): pass
    def error(self, m): print("  yt-dlp:", str(m)[:140])


def kanal_videolari(kanal: str, sekme: str, adet: int) -> tuple[str, list[dict]]:
    if sekme == "shorts":
        return kanal, _shorts_sayfasi(f"https://www.youtube.com/{kanal}/shorts?hl=en&gl=US")[:adet]
    o = {"quiet": True, "no_warnings": True, "skip_download": True, "logger": _Sessiz(),
         "extract_flat": "in_playlist", "ignoreerrors": True, "playlistend": adet}
    with yt_dlp.YoutubeDL(o) as y:
        r = y.extract_info(f"https://www.youtube.com/{kanal}/{sekme}", download=False) or {}
    out = [{"id": e["id"], "baslik": e.get("title") or "", "izlenme": int(e["view_count"])}
           for e in (r.get("entries") or []) if e and e.get("id") and e.get("view_count") is not None]
    return r.get("channel") or kanal, out


def shorts_ara(sorgu: str) -> list[dict]:
    """Bu ay yüklenen Shorts araması."""
    return _shorts_sayfasi(f"https://www.youtube.com/results?search_query={urllib.parse.quote(sorgu)}&sp=EgQIBBAJ&hl=en&gl=US")


def _shorts_sayfasi(url: str) -> list[dict]:
    """Sayfadaki Shorts kutucukları (yt-dlp Shorts'ta izlenme sayısını vermiyor: ytInitialData okunur)."""
    s = requests.get(url, timeout=30, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"}).text
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", s, re.S)
    if not m:
        return []
    bulunan: list = []

    def gez(x):
        if isinstance(x, dict):
            if "shortsLockupViewModel" in x:
                bulunan.append(x["shortsLockupViewModel"])
            for v in x.values():
                gez(v)
        elif isinstance(x, list):
            for v in x:
                gez(v)
    gez(json.loads(m.group(1)))
    carp = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "K": 1e3, "M": 1e6, "B": 1e9}
    out = []
    for b in bulunan:
        try:
            vid = b["onTap"]["innertubeCommand"]["reelWatchEndpoint"]["videoId"]
            a = re.match(r"(.*), ([\d.,]+)\s*(thousand|million|billion|K|M|B)? views?", b.get("accessibilityText", ""), re.S)
            out.append({"id": vid, "baslik": a.group(1),
                        "izlenme": int(float(a.group(2).replace(",", "")) * carp.get(a.group(3), 1))})
        except Exception:  # noqa: BLE001
            continue
    return out


def patlayanlari_bul(ad: str, k: dict, veri: dict) -> list[dict]:
    """Rakip kanalların son videolarında kanalın normalinin (medyan) kat kat üstüne çıkan yeni videolar."""
    t = AYAR["tarama"]
    yeni = []
    for kanal in k["rakipler"]:
        for sekme in k["sekmeler"]:
            try:
                kanal_ad, vids = kanal_videolari(kanal, sekme, t["kanal_basina"])
            except Exception as e:  # noqa: BLE001
                print(f"  ! {kanal}/{sekme}: {type(e).__name__}"); continue
            if len(vids) < 5:
                continue
            medyan = statistics.median(v["izlenme"] for v in vids) or 1
            for v in vids[:12]:                          # son 12 video = yakın zaman
                kat = v["izlenme"] / medyan
                if kat >= t["patlama_esik"] and v["id"] not in veri["gorulen"]:
                    yeni.append({**v, "kanal": kanal_ad, "tur": "Shorts" if sekme == "shorts" else "uzun",
                                 "kat": round(kat, 1), "kaynak": "rakip"})
            time.sleep(1.5)
    for q in k.get("aramalar", []):
        try:
            for v in shorts_ara(q)[:5]:
                if v["izlenme"] >= 300_000 and v["id"] not in veri["gorulen"]:
                    yeni.append({**v, "kanal": "", "tur": "Shorts", "kat": None, "kaynak": f"arama: {q}"})
        except Exception as e:  # noqa: BLE001
            print(f"  ! arama {q}: {type(e).__name__}")
        time.sleep(1.5)
    tek = {v["id"]: v for v in yeni}                     # aynı video iki yoldan gelmişse bir kez
    sirali = sorted(tek.values(), key=lambda v: (-(v["kat"] or 0), -v["izlenme"]))
    for v in sirali:
        v["tarih"], v["kanal_kod"] = BUGUN.isoformat(), ad
        veri["gorulen"][v["id"]] = BUGUN.isoformat()
    print(f"  {ad}: {len(sirali)} yeni patlayan")
    return sirali[:8]


def videoyu_analiz_et(ad: str, k: dict, v: dict) -> str | None:
    """Gemini videoyu YouTube'dan izler (uzun videoda ilk 3 dk: kanca ve yapı orada)."""
    vid = {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={v['id']}"}}
    if v["tur"] == "uzun":
        vid["video_metadata"] = {"start_offset": "0s", "end_offset": "180s"}
    istem = (f"Bu video ({v['tur']}, {sayi(v['izlenme'])} izlenme"
             + (f", kanalının normalinin {v['kat']} katı" if v.get("kat") else "") + f"): \"{v['baslik']}\".\n"
             "İzle ve TÜRKÇE, kısa maddelerle yaz:\n"
             "1) KANCA: ilk 5 saniyede söylenen/gösterilen (birebir) ve neden izleyiciyi tutuyor\n"
             "2) YAPI: bölümler sırayla, merak nasıl canlı tutuluyor\n"
             "3) GÖRSEL: çekim mi animasyon mu harita mı, sahne kaç saniyede değişiyor, ekran yazısı nasıl\n"
             "4) BAŞLIK/KAPAK: neden tıklatıyor\n"
             f"5) BİZE UYARLAMA: şu kanal için ({k['tarif'].strip()}) bu yapıyla yapılabilecek 1 somut konu "
             "ve ilk cümlesi. Kanalın zaten yaptığı konuları önerme: " + k["yapilanlar"].strip())
    return gemini([vid, {"text": istem}])


# ---------------------------------------------------------------- gündem
def gundem_firsatlari(veri: dict) -> dict:
    """Son 24 saatin haberlerinden tarih ve bilgi kanalına uyan güçlü fırsatlar (yoksa boş)."""
    basliklar = []
    for url in AYAR["haberler"]:
        try:
            f = feedparser.parse(requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}).content)
        except Exception:  # noqa: BLE001
            continue
        for e in f.entries[:25]:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if t and time.time() - time.mktime(t) > 36 * 3600:
                continue
            basliklar.append(re.sub(r"\s+", " ", e.get("title", "")).strip())
    basliklar = list(dict.fromkeys(b for b in basliklar if b))[:150]
    if not basliklar:
        return {}
    eski = "; ".join(g["olay"] for g in veri.get("gundem", []))[:1500]
    kanallar = {ad: k for ad, k in AYAR["kanallar"].items() if k.get("gundem")}
    istem = ("Aşağıda son 24 saatin haber başlıkları var. Şu YouTube kanalları için GERÇEKTEN güçlü video fırsatı "
             "olan olayları seç (zayıfsa hiç seçme; her kanal için en çok 2):\n"
             + "\n".join(f"- {ad}: {k['tarif'].strip()}" for ad, k in kanallar.items())
             + "\n\nTarih kanalı için: olayın arkasındaki tarihsel kök (iki ülke neden çatışıyor, hangi eski olay bugünü "
             "açıklıyor, hangi kurum/kural). Bilgi kanalı için: herkesin konuştuğu olayın arkasındaki gizli mekanizma.\n"
             f"Daha önce önerilenleri tekrar etme: {eski}\n\nBaşlıklar:\n" + "\n".join(basliklar)
             + '\n\nJSON döndür: {"tarih": [{"olay": "...", "baglanti": "tarihsel kök/mekanizma, 2 cümle", '
             '"baslik": "önerilen video başlığı (tarih için İngilizce)", "bicim": "Shorts (hızlı, 1-2 gün) ya da uzun", '
             '"kanca": "ilk cümle"}], "bilgi": [...aynı alanlar, başlık Türkçe...]}')
    cevap = gemini([{"text": istem}], json_mu=True)
    try:
        d = json.loads(cevap or "{}")
    except ValueError:
        return {}
    for ad, lst in d.items():
        for g in lst or []:
            veri["gundem"].append({"tarih": BUGUN.isoformat(), "kanal": ad, "olay": g.get("olay", "")})
    return d


# ---------------------------------------------------------------- komutlar
ETIKET = {"spor": "💪 SPOR (TrainLab)", "tarih": "🏛 TARİH (History's Back Room)", "bilgi": "🧠 BİLGİ (Engin Haklı)"}


def gunluk() -> None:
    veri = oku()
    gun = gundem_firsatlari(veri)
    for ad, k in AYAR["kanallar"].items():
        print(f"== {ad}")
        pat = patlayanlari_bul(ad, k, veri)
        veri["patlayan"] += [{x: v[x] for x in ("tarih", "kanal_kod", "id", "baslik", "izlenme", "kat", "kanal", "tur")}
                             for v in pat]
        satir = [f"{ETIKET[ad]} — günlük ({BUGUN.strftime('%d.%m')})"]
        if pat:
            satir.append("\n🔥 Rakipte patlayanlar:")
            for v in pat[:5]:
                kat = f", normalinin {v['kat']} katı" if v.get("kat") else ""
                satir.append(f"• {v['baslik'][:90]} — {v['kanal'] or v['kaynak']} ({sayi(v['izlenme'])}{kat})\n"
                             f"  https://youtu.be/{v['id']}")
            for v in pat[:AYAR["tarama"]["analiz_kanal_basina"]]:
                a = videoyu_analiz_et(ad, k, v)
                if a:
                    veri["analiz"].append({"tarih": BUGUN.isoformat(), "kanal_kod": ad, "id": v["id"],
                                           "baslik": v["baslik"], "ozet": a[:2500]})
                    satir.append(f"\n🔎 Analiz: {v['baslik'][:80]}\n{a.strip()}")
        for g in gun.get(ad, []) or []:
            satir.append(f"\n📰 Gündemden fırsat: {g.get('olay','')}\n  Bağlantı: {g.get('baglanti','')}\n"
                         f"  Başlık: {g.get('baslik','')} ({g.get('bicim','')})\n  İlk cümle: {g.get('kanca','')}")
        if len(satir) > 1:
            telegram("\n".join(satir))
        yaz(veri)                                        # her kanaldan sonra kaydet: iş yarıda kesilse de kalsın


def haftalik() -> None:
    veri = oku()
    hafta = (BUGUN - dt.timedelta(days=7)).isoformat()
    for ad, k in AYAR["kanallar"].items():
        pat = [p for p in veri["patlayan"] if p["kanal_kod"] == ad and p["tarih"] >= hafta]
        anl = [a for a in veri["analiz"] if a["kanal_kod"] == ad and a["tarih"] >= hafta]
        gun = [g["olay"] for g in veri["gundem"] if g["kanal"] == ad and g["tarih"] >= hafta]
        istem = (f"Sen bu YouTube kanalının içerik stratejistisin: {k['ad']}.\n{k['tarif'].strip()}\n\n"
                 f"YAPILMIŞ konular (tekrar önerme): {k['yapilanlar'].strip()}\n\n"
                 "Bu hafta rakiplerde patlayanlar:\n"
                 + ("\n".join(f"- {p['baslik']} ({p['kanal']}, {sayi(p['izlenme'])}"
                              + (f", normalinin {p['kat']} katı" if p.get('kat') else "") + ")" for p in pat[:20]) or "- yok")
                 + "\n\nVideo analizleri:\n" + ("\n---\n".join(a["ozet"][:1200] for a in anl[:4]) or "yok")
                 + "\n\nGündem fırsatları: " + ("; ".join(gun) or "yok")
                 + f"\n\nGÖREV: Bu hafta için {k['istenen']} öner. Her öneri için:\n"
                 "• Başlık (tarih kanalı İngilizce + parantezde Türkçesi; diğerleri Türkçe)\n"
                 "• İlk 5 saniye cümlesi (çelişki/iddia; ısınma yok)\n"
                 "• Neden şimdi: hangi rakip videosu ya da gündem bunu destekliyor (somut)\n"
                 "• Yapı: 3-4 perde, her biri tek satır\n"
                 "• Kapak: 2-4 kelime\n"
                 "Shorts önerileri tek bir soruyu baştan sona cevaplasın, uzun videonun ana cevabını vermesin.\n"
                 "Bilgileri uydurma; doğrulanması gereken rakam/iddiaya (doğrula) yaz. Türkçe, sade, kısa yaz.")
        plan = gemini([{"text": istem}])
        telegram(f"{ETIKET[ad]} — HAFTALIK PLAN ({BUGUN.strftime('%d.%m')})\n\n" + (plan or "Gemini cevap vermedi; yarın tekrar denenecek."))
        if not plan:
            return
    veri["son_haftalik"] = BUGUN.isoformat()
    yaz(veri)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "hepsi"
    if cmd in ("gunluk", "hepsi"):
        gunluk()
    if cmd == "haftalik" or (cmd == "hepsi" and (BUGUN.weekday() == AYAR["tarama"]["haftalik_gun"]
                                                  or oku().get("son_haftalik", "") < (BUGUN - dt.timedelta(days=7)).isoformat())):
        haftalik()
