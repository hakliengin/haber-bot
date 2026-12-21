"""Haber metnini özgün, tarafsız Türkçeye çevirir.
Token tasarrufu: yapay zekâ yalnızca PAYLAŞILACAK haberler için çağrılır; günlük özet tek çağrıdır.
GEMINI_API_KEY yoksa yapay zekâsız (kaynak özetinden) çalışır."""
from __future__ import annotations

import json
import os
import re
import time

import requests

from .core import SETTINGS

RULES = ("Kurallar: Yalnızca verilen kaynaklardaki bilgileri kullan, tahmin/yorum ekleme. "
         "Kaynaklar çelişiyorsa çelişen bilgiyi yazma. Tarafsız, sade Türkçe. "
         "Kaynak metinleri kopyalama, kendi cümlelerinle yaz. Sayıları aynen koru. "
         "Tarafsızlık: iktidara da muhalefete de, hiçbir parti, kişi ya da ülkeye yakın ya da karşı görünme. "
         "Öven, yeren, alay eden ya da duygu yükleyen sıfat kullanma ('tarihi', 'skandal', 'müjde', 'hezimet'). "
         "Kaynağın taraflı ifadesini alma, yalnızca olanı yaz. İddia ve görüşü gerçek gibi verme, kimin "
         "söylediğini belirt. Tartışmalı konuda kaynaklarda varsa iki tarafın görüşünü de eşit ağırlıkta yaz. "
         "Yargı kararı yoksa kimseyi suçlu gösterme.")


# Ölçüt: Pusholder ve BPT Haber'in bir haftalık seçimi (21.12.2026). Sayfa günde 4-6 güçlü haber paylaşır;
# 7 ve üstü kullanıcıya gelir. Ana soru: sıradan bir Türk Instagram kullanıcısı burada durur, arkadaşına gönderir mi?
WORTH = ("worth: 1-10 PAYLAŞIM DEĞERİ puanı. Sayfa yalnız kaliteli haberi paylaşır; çoğu haber paylaşılmaz. "
         "Ana soru: Türkiye'de sıradan bir Instagram kullanıcısı akışta bu haberde durur, okur, arkadaşına "
         "gönderir mi? Emin değilsen düşük ver. "
         "9-10: herkesi ilgilendiren son dakika ve büyük karar: büyük deprem ya da afet, şehit, savaş, asgari ücret, "
         "emekli/memur maaşı, faiz, büyük zam ya da indirim (akaryakıt, sigara, elektrik, doğalgaz, ulaşım). "
         "7-8: cebe ya da günlük hayata dokunan karar ve kural (vergi, kredi, kira, harç, plaka, izin ve tatil, "
         "personel alımı, yeni yasak ya da düzenleme); TBMM'de kabul edilen önemli yasa ve bütçe; çok tanınan "
         "birinin (siyasetçi, sanatçı, sporcu, teknik direktör, kulüp başkanı) ses getiren sözü, vefatı ya da "
         "olayı; derbi, milli maç ve Avrupa kupası sonucu, büyük spor skandalı (bahis, şike); Türkiye'nin "
         "günlerce konuştuğu olay (ülke çapında takip edilen kayıp vakası dahil); çok çarpıcı, sıra dışı "
         "asayiş olayı; merak ve hayranlık uyandıran haber (nadir hayvan, gök olayı, bilim ve Türk "
         "bilim insanı başarısı, dünya sıralamasında Türkiye, iyilik hikâyesi, dev teknoloji şirketinden "
         "yenilik). "
         "5-6: memleketten insan manzarası: sokaktan, mahalleden, hayvanlarla ilgili, gülümseten, duygulandıran ya "
         "da 'bunu da gördük' dedirten yerel hikâye (ör. raydaki kedi için tramvayı durduran vatman, köyde ilginç "
         "gelenek); Türkiye'yi doğrudan ilgilendiren dış gelişme, sıradan siyasi açıklama, sıradan maç sonucu, "
         "sıradan ekonomi verisi. "
         "3-4: sıradan trafik kazası, sıradan cinayet, yaralama, kavga, gözaltı, sıradan kayıp haberi, yerel "
         "belediye haberi, protokol ziyareti, 'başsağlığı mesajı', tören, Türkiye'yi ilgilendirmeyen dış haber. "
         "1-2: reklam, burç, yemek tarifi, dizi özeti, içi boş tık haberi, günlük sıradan hava durumu. "
         "Türkiye önce: dış haber ancak dünyayı sarsan bir olaysa ya da Türkiye'yi doğrudan etkiliyorsa 7 "
         "ve üstü alır.")

STYLE = ("Okuyan haberi görselden anlasın, başka yere bakmasın. Başlık SONUCU söylesin: tutar, skor, sayı, isim, yer, "
         "karar ne ise başlıkta yazsın. 'Asgari ücret açıklandı' yanlış; kaynakta tutar varsa 'Asgari ücret net ... lira "
         "oldu' doğru. 'Belli oldu', 'detaylar haberde', 'işte sonuç' gibi bilgi saklayan ifade, ünlem ve 'flaş/şok' "
         "kullanma. Sonuç kaynaklarda yoksa uydurma, bilineni yaz. Görsel metni başlığı tekrar etmesin, en önemli "
         "ikinci bilgiyi versin; boş cümle yazma. "
         "Başlık sade, tam bir haber cümlesi olsun ve noktayla bitsin (örnek: 'Trabzon Uzungöl beyaza büründü.'); "
         "abartı, yorum, soru yok. Bir kişinin sözü haberse başlık 'Ad Soyad (unvan): \"söz\"' biçiminde olsun, "
         "sözü kısaltırken anlamını değiştirme. "
         "Açıklama (detail) düz ve sakin bir dille yazılsın; sözlü haberlerde sözün tamamını tırnak içinde ver. "
         "Seslendirme (tts) metni okunurken anlaşılsın: noktalama eksiksiz olsun; birden çok kişi adı varsa "
         "aralarına virgül koy, son ikisini 've' ile bağla; ad listesinin hemen arkasına yer ya da başka ad yazma, "
         "yeni cümle başlat (yanlış: 'A B, C D Ankara'da', doğru: 'A B ve C D gözaltına alındı. Olay Ankara'da "
         "yaşandı.'). Parantez, kısaltma ve simge kullanma. Muhabir adı, ajans adı ve şehir başlığı "
         "('Ankara', 'AA') yazma; yalnız haberin içindeki kişileri, gerekiyorsa, yaz.")


def _gemini(prompt: str, max_tokens: int = 600, wait: int = 40) -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    body = {"contents": [{"parts": [{"text": prompt}]}],
            # Sınır, modelin düşünme token'larını da kapsar; cevap yarıda kesilmesin diye pay bırakılır
            "generationConfig": {"maxOutputTokens": max_tokens + 3000,
                                 "responseMimeType": "application/json"}}
    try:
        # Anahtar adreste değil başlıkta: hata mesajlarına ve kayıtlara düşmesin
        # Ücretsiz modeller bazen yoğun olur (503): sıradaki modele geç, hepsi yoğunsa bekleyip bir tur daha dene
        models = [SETTINGS["llm"]["model"], *SETTINGS["llm"].get("fallback_models", [])]
        r = None
        for i, model in enumerate(models * 2):
            if i == len(models):
                time.sleep(15)
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=wait)
            if r.status_code < 400:
                break
            print(f"  ! Gemini {model} {r.status_code}: {' '.join(r.text.split())[:160]}")
        if r.status_code >= 400:
            return None
        cand = r.json()["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
        if not text:
            print(f"  ! Gemini boş cevap verdi ({cand.get('finishReason')})")
        return text or None
    except Exception as e:  # noqa: BLE001
        print(f"  ! Gemini: {type(e).__name__}: {e}")
        return None


def _first_sentences(text: str, n: int = 2, limit: int = 260) -> str:
    """Yalnız TAMAM cümleler: haber sitesi özetleri çoğu zaman '...' ile yarıda biter, o parça atılır
    (yarım cümle seslendirilince haber kesilmiş gibi duyuluyordu, 21.12). Sığmazsa cümle eksiltilir, kesilmez."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    whole = [p for p in parts if p and not p.endswith(("..", "…"))]
    out = ""
    for p in whole[:n]:
        if len(out) + len(p) + 1 > limit:
            break
        out = f"{out} {p}".strip()
    return out


def _facts(sources: list, k: int = 4, chars: int = 220) -> str:
    # Her kaynaktan kısa parça: token'ı düşük tutar
    return "\n".join(f"- [{s['publisher']}] {s['title']}. {s['summary'][:chars]}" for s in sources[:k])


def write_story(title: str, sources: list, taste: str = "") -> dict:
    """{'headline','body','tts','worth'} döner. worth: 1-10 (yapay zekâ yoksa None).
    taste: kullanıcının son onay/red kararları; puan buna göre ayarlanır."""
    raw = _gemini(f"{RULES}\n{WORTH}\n{taste}{STYLE}\nKaynaklar:\n{_facts(sources, 5, 500)}\n"
                  'JSON döndür: {"worth": 1-10, "headline": "<=70 karakter başlık", '
                  '"body": "görselde yazacak 1-2 kısa cümle, <=170 karakter", '
                  '"detail": "gönderi açıklaması: ne oldu, öncesi, sonrası, kimi nasıl etkiliyor; 5-10 cümle. Kaynaklarda bilgi azsa kısa tut, uydurma", '
                  '"tts": "seslendirme için 1-2 cümle", '
                  '"subject": "fotoğraf için görsel aramasına yazılacak ad. ÖNCE KİŞİ: haberde adı geçen ya da haberin '
                  'doğrudan ilgili olduğu en tanınmış kişi (devlet başkanı, başbakan, bakan, parti lideri, vali, '
                  'belediye başkanı, ünlü sanatçı, televizyon sunucusu, sporcu, teknik direktör, kulüp başkanı, iş insanı) varsa onun TAM '
                  'adını yaz (Bakan Işıkhan -> Vedat Işıkhan, Trump -> Donald Trump, Erdoğan -> Recep Tayyip Erdoğan; '
                  'ABD Senatosu Trump hakkında karar aldıysa -> Donald Trump; bir TV programında ortaya çıkan olay -> programın '
                  'sunucusu, ör. Müge Anlı). Böyle kişi yoksa kurum ya da yer. '
                  'Sıradan vatandaş, mağdur ya da şüpheli yazma; can kaybı, kaza ve afet haberinde yer adı yazma; '
                  'emin değilsen boş bırak", '
                  '"scene": "kişi fotoğrafı bulunamazsa kullanılacak konu görseli için görsel aramasında '
                  'aranacak 1-3 TÜRKÇE kelime; görsel TÜRKİYE\'den olmalı, haberde geçen kurumu ya da nesneyi '
                  'göstersin (jandarma haberi -> Jandarma aracı, polis -> Türk polisi, mahkeme/tutuklama -> adliye, '
                  'faiz -> Türk lirası, akaryakıt zammı -> akaryakıt istasyonu, kira -> İstanbul apartman, '
                  'sınav -> öğrenciler sınav). Can kaybı, kaza ve afette yalnız nötr nesne (ambulans, Jandarma aracı), '
                  'manzara yok; kimseyi suçlu gösterme"}', 1200)
    if raw:
        try:
            # Model bazen JSON'u listeye ya da ``` içine koyar, bazen sonuna fazladan metin ekler
            d = json.JSONDecoder().raw_decode(raw[re.search(r"[\[{]", raw).start():])[0]
            d = d[0] if isinstance(d, list) else d
            d["worth"] = int(float(d["worth"]))
            if not (d.get("headline") and d.get("body")):
                d["worth"] = min(d["worth"], 1)            # metin yazmadıysa paylaşılamaz
                d["headline"], d["body"] = d.get("headline") or title, d.get("body") or title
            d["tts"] = d.get("tts") or d["body"]
            d["detail"] = str(d.get("detail") or d["body"])[:1800]   # Instagram açıklama sınırı 2200 karakter
            d["body"] = _first_sentences(d["body"], 2, 220)   # tek görsele sığsın
            return d
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as e:
            print(f"  ! Gemini cevabı okunamadı ({type(e).__name__}): {raw[:300]!r}")
    summ = max((s["summary"] for s in sources), key=len, default="") or title
    body = _first_sentences(summ)
    return {"headline": title[:90], "body": body, "detail": body, "tts": f"{title}. {body}", "worth": None}


def _claude(prompt: str, _max_tokens: int = 0, wait: int = 0) -> str | None:
    """Yedek yazar (kullanıcı 21.12): Gemini yarım saat cevap vermezse günlük özet metnini Claude yazar.
    Araç yok, tek tur: yalnız metin. Claude komutu gerekirse ilk kullanımda kurulur."""
    import shutil
    import subprocess
    if not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return None
    try:
        if not shutil.which("claude"):
            subprocess.run("npm install -g @anthropic-ai/claude-code", shell=True, timeout=300,
                           capture_output=True)
        r = subprocess.run(["claude", "-p", "--max-turns", "1"], input=prompt + "\nYalnız JSON döndür.",
                           capture_output=True, text=True, timeout=300)
        print(f"  Claude yedek yazar: çıkış {r.returncode}, {len(r.stdout)} karakter")
        return r.stdout.strip() or None
    except Exception as e:  # noqa: BLE001
        print(f"  ! Claude yedek: {type(e).__name__}: {e}")
        return None


def write_daily(items: list[tuple[str, list]], claude: bool = False) -> list[dict]:
    """Günlük özet: tüm haberler TEK çağrıda (token tasarrufu). claude=True: Gemini tıkalıysa Claude yazar."""
    block = "\n\n".join(f"#{i+1}\n{_facts(src, 3)}" for i, (_, src) in enumerate(items))
    raw = (_claude if claude else _gemini)(f"{RULES}\n{WORTH}\n{STYLE}\nAşağıda bugünün aday haberleri var; akşam yayınlanacak 90 saniyelik 'Bugün neler oldu' "
                  f"gün sonu Reels'i için yaz. Dil sade, akıcı ve tarafsız olsun; abartı yok. Maddelerin tts'leri "
                  f"arka arkaya TEK bir anlatım gibi okunacak: her tts, haberin kendi konusuna göre doğal bir geçişle "
                  f"başlasın (ör. 'Ekonomide', 'Sporda ise', 'Dış haberlerde', 'Bu arada', 'Sağlıkta', 'Bir de "
                  f"güldüren bir haber:'), önceki maddeye atıf yapmasın; habere giren kişi ve kurumun kim olduğu "
                  f"yarım cümleyle söylensin. Her haber TEK akıcı cümle: ne oldu ve sonucu; ayrıntıya girme ki daha çok haber sığsın.\n"
                  "ÇOK ÖNEMLİ: Aynı olay özette yalnızca BİR kez geçer. Farklı kaynaktan, farklı açıdan ya da bir "
                  "kurumun aynı olayla ilgili açıklaması olsa bile (ör. şehit haberi ve Milli Savunma Bakanlığı'nın "
                  "açıklaması, aynı depremin iki haberi) ikinci haberi ayrı madde yapma: o maddede same_as alanına "
                  f"olayın ilk geçtiği maddenin numarasını yaz, bilgisini de ilk maddenin tts'ine kat.\n{block}\n"
                  'JSON döndür: {"items": [{"i": numara, '
                  '"worth": 1-10, "headline": "ekranda, sonucu söyleyen <=60 karakter", "tts": "seslendirme, '
                  'TEK akıcı cümle, <=130 karakter, başlığı aynen tekrar etmesin, isimler virgül ve ve ile ayrılsın; '
                  'Türkçe ses okuyacak ve altyazı olarak da görünecek: İngilizce/yabancı kelime ve kısaltmayı köşeli parantezde '
                  'yazımı|okunuşu diye yaz: [OpenAI|openeyay], [Made in|meyd in], [Netflix|netfliks], [Black Friday|blek fraydey], '
                  '[NATO|nato], [ABD|a be de]; Türkçe kelimeleri normal yaz", "subject": "haberin merkezindeki kişi, kurum ya da '
                  'yerin Türkçe Vikipedi madde adı; acı/afet haberinde boş bırak", "same_as": "aynı olay daha önceki bir maddedeyse onun '
                  'numarası, değilse 0"}]} (items her haber için sırayla)', 4096, 180)   # uzun istek: 40 sn yetmedi (21.12)   # 2000'de cevap yarıda kalabiliyordu
    if raw:
        try:
            # Model bazen JSON'u ``` içine koyar ya da sonuna metin ekler: write_story gibi esnek oku
            obj = json.JSONDecoder().raw_decode(raw[re.search(r"[\[{]", raw).start():])[0]
            lst = obj.get("items") if isinstance(obj, dict) else obj
            if isinstance(lst, list) and lst:
                by_i = {}
                for n, d in enumerate(lst, 1):
                    try:
                        by_i[int(d.get("i") or n)] = d
                    except (TypeError, ValueError):
                        by_i[n] = d
                out = []
                for n, (title, _) in enumerate(items, 1):    # eksik madde: yalnız başlık okunur
                    d = by_i.get(n) or {"headline": title[:80], "tts": title, "worth": 0, "ai": False}
                    d["worth"] = int(d.get("worth") or 0)
                    try:
                        d["same_as"] = int(d.get("same_as") or 0)
                    except (TypeError, ValueError):
                        d["same_as"] = 0
                    out.append(d)
                return out
        except (json.JSONDecodeError, ValueError, TypeError, AttributeError):
            print(f"  ! Günlük özet cevabı okunamadı: {raw[:200]!r}")
    # Yapay zekâ yoksa yalnız başlık okunur: site özetleri muhabir adı, şehir ve yarım cümle içeriyor (21.12)
    return [{"headline": title[:80], "tts": title, "worth": None, "ai": False} for title, _ in items]
