"""Söz sayfası (kullanıcı 22.12.2026): kitaplardan, şairlerden, düşünürlerden GERÇEK alıntı + kısa edebi yorum.

Sözü yapay zekâ YAZMAZ: Vikisöz'den (kaynaklı söz arşivi) gelir, Gemini yalnız seçer, yorumlar, vurgu
kelimelerini ve duyguyu belirler. Seçilen söz kaynak metinde birebir geçmek zorunda (uydurma engeli).
Her gönderi Telegram'dan kullanıcının onayına gider; onaysız paylaşım yok.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

KOK = Path(__file__).resolve().parent
VERI = KOK.parent / "data" / "soz.json"
CIKTI = KOK.parent / "out" / "soz"
H = {"User-Agent": "soz-sayfasi/1.0 (https://github.com/hakliengin/haber-bot)"}   # Wikimedia iletişimli ad ister
MODELLER = ["gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-3.1-flash-lite"]

# Vikisöz'de taranacak sayfalar: kategoriler + dünya klasikleri (siyasetçi/gazeteci ağırlıklı kategoriler alınmaz)
KATEGORILER = ["Kategori:Türk şairler", "Kategori:Romanlar", "Kategori:Filozoflar"]   # "Kitaplar" akademik kitap dolu
KLASIKLER = """Fyodor Dostoyevski|Lev Tolstoy|Albert Camus|Franz Kafka|Friedrich Nietzsche|Seneca|Marcus Aurelius|
Arthur Schopenhauer|Sabahattin Ali|Oğuz Atay|Yusuf Atılgan|Cemal Süreya|Nazım Hikmet|Orhan Veli Kanık|Turgut Uyar|
Attila İlhan|Mevlânâ Celâleddîn-i Rûmî|Yunus Emre|Michel de Montaigne|Epiktetos|Victor Hugo|Stefan Zweig|Hermann Hesse|
Rainer Maria Rilke|Johann Wolfgang von Goethe|William Shakespeare|Halil Cibran|Rabindranath Tagore|Anton Çehov|
Sokrates|Platon|Aristoteles|Konfüçyüs|Lao Tzu|Søren Kierkegaard|Jean-Paul Sartre|Simone de Beauvoir|Virginia Woolf|
Oscar Wilde|Mark Twain|Ernest Hemingway|George Orwell|Gabriel García Márquez|Jorge Luis Borges|Fernando Pessoa|
Ahmet Hamdi Tanpınar|Peyami Safa|Necip Fazıl Kısakürek|Sait Faik Abasıyanık|Ahmet Haşim|Yahya Kemal Beyatlı|Kuran|İncil|Tevrat|Zebur|Mesnevi|Bhagavad Gita|Tao Te Ching|
Dhammapada|Gılgamış Destanı|Hafız-ı Şirazi|Ömer Hayyam|Sadi|Feridüddin Attar|Muhyiddin İbn Arabi|
Edip Cansever|Özdemir Asaf|Ümit Yaşar Oğuzcan|Can Yücel|Aziz Nesin|Orhan Pamuk|Elif Şafak|İlber Ortaylı|
Paulo Coelho|Antoine de Saint-Exupéry|Jack London|Charles Bukowski|Edgar Allan Poe|Honoré de Balzac|Ivan Turgenyev|
Maksim Gorki|Lucius Annaeus Seneca|Blaise Pascal|Baruch Spinoza|Voltaire|Jean-Jacques Rousseau|Carl Gustav Jung|
Sigmund Freud|Viktor Frankl|Erich Fromm|Cicero|Herakleitos|Diogenes|Buda|Hz. Ali|Şems-i Tebrizi|Hacı Bektaş-ı Veli"""
# Dünya (kullanıcı 22.12: tüm milletler, tüm dinler, tüm kutsal kitaplar; ölçüt: okuyanda bir şey uyandırsın)
DUNYA = """Fyodor Dostoyevsky|Leo Tolstoy|Albert Camus|Franz Kafka|Friedrich Nietzsche|Seneca the Younger|Marcus Aurelius|
Arthur Schopenhauer|Rumi|Hafez|Omar Khayyám|Khalil Gibran|Rabindranath Tagore|Rainer Maria Rilke|Fernando Pessoa|
Jorge Luis Borges|Pablo Neruda|Octavio Paz|Emily Dickinson|Walt Whitman|Ralph Waldo Emerson|
Henry David Thoreau|Virginia Woolf|Oscar Wilde|Herman Melville|Victor Hugo|Marcel Proust|Milan Kundera|Haruki Murakami|
Yasunari Kawabata|Laozi|Confucius|Zhuangzi|Gautama Buddha|Bhagavad Gita|Tao Te Ching|Dhammapada|Bible|Ecclesiastes|
Psalms|Book of Proverbs|Quran|Talmud|Upanishads|Epictetus|Michel de Montaigne|Blaise Pascal|Søren Kierkegaard|
Viktor Frankl|Carl Jung|Erich Fromm|Hermann Hesse|Stefan Zweig|Anton Chekhov|Ivan Turgenev|Boris Pasternak|
Aleksandr Solzhenitsyn|Gabriel García Márquez|Isabel Allende|Toni Morrison|Maya Angelou|James Baldwin|Chinua Achebe|
Nikos Kazantzakis|Constantine P. Cavafy|Homer|Sophocles|Euripides|Heraclitus|Socrates|Plato|Aristotle|Diogenes of Sinope|
Simone Weil|Hannah Arendt|Ludwig Wittgenstein|Antoine de Saint-Exupéry|Samuel Beckett|Ernest Hemingway|John Steinbeck|
F. Scott Fitzgerald|William Shakespeare|John Milton|William Blake|John Keats|Percy Bysshe Shelley|Lord Byron|T. S. Eliot|
W. B. Yeats|Mary Oliver|Charles Bukowski|Sylvia Plath|Edgar Allan Poe|Mark Twain|George Orwell|Aldous Huxley|Kurt Vonnegut"""
# Kişisel gelişim (kullanıcı 22.12: payı artsın): disiplin, irade, pes etmemek, karakter; eril, sağlam ton
GELISIM_EN = """Marcus Aurelius|Seneca the Younger|Epictetus|Viktor Frankl|Ralph Waldo Emerson|Theodore Roosevelt|
Miyamoto Musashi|Sun Tzu|Confucius|Friedrich Nietzsche|Aristotle|Socrates|Plato|Heraclitus|Henry David Thoreau|
Johann Wolfgang von Goethe|Lao Tzu|Zhuangzi|Rumi|Khalil Gibran|Fyodor Dostoyevsky|Leo Tolstoy|Albert Camus|
Søren Kierkegaard|Arthur Schopenhauer|Michel de Montaigne|Baltasar Gracián|François de La Rochefoucauld|Cicero|
Plutarch|Thucydides|Carl Jung|William James|Hermann Hesse|Rainer Maria Rilke|Ernest Hemingway|Jack London|
Nelson Mandela|Frederick Douglass|Booker T. Washington|Abraham Lincoln|Muhammad Ali|Bruce Lee|Leonardo da Vinci"""   # pop-motivasyoncular yok
GELISIM_TR = ["Mustafa Kemal Atatürk", "Mevlânâ Celâleddîn-i Rûmî", "Yunus Emre", "Hz. Ali", "Şems-i Tebrizi",
              "Hacı Bektaş-ı Veli", "Nazım Hikmet", "Cemil Meriç", "Necip Fazıl Kısakürek", "İlber Ortaylı", "Aziz Sancar"]
DUYGULAR = ["hüzünlü", "umutlu", "karanlık", "sakin", "tutkulu", "düşünceli"]

W, Hh = 1080, 1350
SARI, BEYAZ, GRI = (245, 197, 66), (240, 238, 232), (150, 148, 140)
ZEMINLER = [((6, 6, 7), (20, 20, 22)), ((8, 7, 6), (22, 20, 18)), ((5, 6, 8), (16, 18, 22)),
            ((7, 6, 8), (20, 18, 23)), ((4, 4, 4), (18, 18, 18)), ((8, 7, 5), (21, 19, 15))]   # siyah tonları (kullanıcı 22.12)


# ---------------------------------------------------------------- ortak
def oku() -> dict:
    try:
        return json.loads(VERI.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"kullanilan": [], "sayfalar": [], "kuyruk": {}, "offset": 0}


def yaz(d: dict) -> None:
    VERI.parent.mkdir(exist_ok=True)
    VERI.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def gemini(istem: str) -> dict | None:
    key = os.environ.get("GEMINI_API_KEY")
    govde = {"contents": [{"parts": [{"text": istem}]}],
             "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}}
    for tur in range(3):
        for m in MODELLER:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                  headers={"x-goog-api-key": key}, json=govde, timeout=120)
                if r.ok:
                    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                print(f"  ! Gemini {m} {r.status_code}")
            except Exception as e:  # noqa: BLE001
                print(f"  ! Gemini {m}: {type(e).__name__}")
        time.sleep(30 * (tur + 1))
    return None


# ---------------------------------------------------------------- kaynak (Vikisöz)
def _api(host: str = "tr.wikiquote.org", **p) -> dict:
    for i in range(4):
        r = requests.get(f"https://{host}/w/api.php", params={"format": "json", **p}, headers=H, timeout=30)
        if r.ok and r.text.lstrip().startswith("{"):
            return r.json()
        print(f"  ! {host} {r.status_code}"); time.sleep(5 * (i + 1))
    raise RuntimeError(f"{host} cevap vermedi")


def sayfa_listesi(veri: dict) -> list[str]:
    if veri.get("sayfalar"):
        return veri["sayfalar"]
    out = [s.strip() for s in KLASIKLER.replace("\n", "").split("|") if s.strip()]
    for kat in KATEGORILER:
        c = None
        while True:
            j = _api(action="query", list="categorymembers", cmtitle=kat, cmlimit=500, cmnamespace=0,
                     **({"cmcontinue": c} if c else {}))
            out += [x["title"] for x in j["query"]["categorymembers"]]
            c = j.get("continue", {}).get("cmcontinue")
            if not c:
                break
    veri["sayfalar"] = list(dict.fromkeys(out))
    return veri["sayfalar"]


def _temizle(t: str) -> str:
    t = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}|<[^>]+>|'{2,}", "", t)
    t = re.sub(r"\((?:[^()]*\d{4}[^()]*|s\.\s*\d+[^()]*)\)", "", t)    # (Tahir, 2019, s.29) gibi kaynak notu
    t = re.sub(r"^[.…\s]+", "", t)                                    # baştaki "..": yarım alıntı işareti
    return re.sub(r"\s+", " ", t).strip(" *:")


def adaylar(baslik: str, host: str = "tr.wikiquote.org") -> list[dict]:
    """Sayfadaki üst düzey madde işaretli sözler + hangi eserin başlığı altında oldukları."""
    try:
        w = _api(host, action="parse", page=baslik, prop="wikitext", redirects=1)["parse"]["wikitext"]["*"]
    except Exception:  # noqa: BLE001
        return []
    eser, out = "", []
    for satir in w.splitlines():
        m = re.match(r"^(={2,4})\s*(.*?)\s*\1\s*$", satir)
        if m:
            b = _temizle(m.group(2))
            eser = "" if re.search(r"(?i)söz|hakkında|kaynak|bağlantı|ayrıca|dış|quotes|about|sources|see also|external|disputed|misattributed", b) else re.sub(r"\(\d{4}\)", "", b).strip()
            if re.search(r"(?i)hakkında|about|disputed|misattributed|attributed", b):
                eser = "__atla__"
            continue
        if satir.startswith("* ") or (satir.startswith("*") and not satir.startswith("**")):
            t = _temizle(satir)
            if eser != "__atla__" and 40 <= len(t) <= 420 and not t.endswith(":"):
                out.append({"soz": t, "eser": eser})
    return out


def soz_bul(veri: dict, deneme: int = 6) -> dict | None:
    sayfalar = sayfa_listesi(veri)
    for _ in range(deneme):
        zar = random.random()     # eski düzen sürer, gelişim araya girer (kullanıcı 22.12): %30 gelişim, %35 dünya, %35 Türkçe
        gelisim = zar < 0.30
        dunya = (gelisim and random.random() < 0.8) or (not gelisim and zar < 0.65)
        host = "en.wikiquote.org" if dunya else "tr.wikiquote.org"
        if gelisim:
            baslik = random.choice([x.strip() for x in GELISIM_EN.replace("\n", "").split("|")] if dunya else GELISIM_TR)
        else:
            baslik = random.choice([x.strip() for x in DUNYA.replace("\n", "").split("|")] if dunya else sayfalar)
        ad = [a for a in adaylar(baslik, host) if hashlib.md5(a["soz"].encode()).hexdigest()[:10] not in veri["kullanilan"]]
        if len(ad) < 2:
            continue
        random.shuffle(ad)
        ad = ad[:25]
        liste = "\n".join(f"{i}. {a['soz']}" + (f"  [eser: {a['eser']}]" if a["eser"] else "") for i, a in enumerate(ad))
        d = gemini(
            f"Sayfa: {baslik} ({host}). Aşağıdaki gerçek alıntılardan Instagram'da okuyanı durdurup kaydettirecek, "
            "paylaşma isteği uyandıracak EN İYİ birini seç. Şartlar: tek başına anlamı TAM (yarım mısra, bağlamsız "
            "parça, cümle ortasında biten olmaz), derin ve evrensel (insan, hayat, aşk, yalnızlık, zaman, ölüm, umut, "
            "pes etmemek, insan doğası, evren); kutsal kitaplardan, her dinden ve milletten olabilir; ama siyasi propaganda, "
            "dinler arası kavga/aşağılama, nefret, cinsellik, belirli kişiye saldırı OLMAZ. Akademik/ders kitabı dili olmaz. "
            + ("Alıntılar İngilizce: seçtiğini Türkçeye edebi ve SADIK çevir (anlam eklemeden). " if dunya else "")
            + ("BU GÖNDERİ KİŞİSEL GELİŞİM: disiplin, irade, pes etmemek, karakter, cesaret, alışkanlık, zorluğa "
               "dayanmak, kendini aşmak konulu sözü seç; sağlam ve erkeksi bir ton. Poster/motivasyon sayfası klişesi "
               "(\"hayallerinin peşinden git\", \"asla vazgeçme\" tadında, herkesin bildiği boş laflar) KESİNLİKLE OLMAZ: "
               "düşünce derinliği olan, ilk kez duyulunca durduran söz olsun; yoksa secim = -1. "
               "Yorum da okuyanı harekete geçirsin. " if gelisim else "") +
            "Hiçbiri bu çıtayı geçmiyorsa secim = -1.\n\n" + liste +
            '\n\nJSON: {"secim": numara, "yazar": "sözün sahibi (sayfa bir eserse eserin yazarı)", '
            '"eser": "eser adı ya da boş (Türkçe bilinen adıyla)", '
            + ('"ceviri": "seçilen sözün Türkçe çevirisi", ' if dunya else "") + '"yorum": "sözün altına bizim yazacağımız 1-2 cümlelik edebi, felsefi yorum; '
            'sözü tekrar etmesin, okuyanın kendi hayatına dokunsun, klişe olmasın, en çok 160 karakter", '
            '"vurgu": ["sözün içinden BİREBİR alınmış 1-3 vurucu kelime/kısa ifade (sarıya boyanacak)"], '
            f'"duygu": "{"|".join(DUYGULAR)}", "tema": "tek kelime", "puan": 1-10}}')
        if not d or not isinstance(d.get("secim"), int) or not 0 <= d["secim"] < len(ad) or d.get("puan", 0) < 7:
            continue
        a = ad[d["secim"]]
        metin = (d.get("ceviri") or "").strip() if dunya else a["soz"]
        if not metin or (d.get("yazar") or "").lower() in ("", "vikisöz", "wikiquote"):
            continue
        d["vurgu"] = [v for v in d.get("vurgu", []) if v and v in metin][:3]      # uydurma vurgu atılır
        return {"soz": metin, "orijinal": a["soz"] if dunya else "", "yazar": d["yazar"], "eser": d.get("eser") or a["eser"],
                "yorum": d.get("yorum", ""), "vurgu": d["vurgu"], "duygu": d.get("duygu", "düşünceli"),
                "tema": d.get("tema", ""), "kaynak": f"https://{host}/wiki/{baslik.replace(' ', '_')}",
                "id": hashlib.md5(a["soz"].encode()).hexdigest()[:10]}
    return None


# ---------------------------------------------------------------- görsel
# Arka plan: telifi bitmiş ressam tabloları, karartılmış (kullanıcı 22.12). Kaynak: Vikimedya Commons.
RESSAMLAR = {   # duyguya göre; hepsi telifi bitmiş (ölümünden 70+ yıl geçmiş) ressamlar
    "hüzünlü": ["Isaac Levitan", "Caspar David Friedrich", "Vilhelm Hammershøi", "John Atkinson Grimshaw", "Arnold Böcklin",
                "Alfred Sisley", "Jean-François Millet", "Edvard Munch", "George Inness", "Johan Christian Dahl"],
    "umutlu": ["Claude Monet", "Ivan Shishkin", "Albert Bierstadt", "Camille Pissarro", "Thomas Cole", "Carl Larsson",
               "Frederic Edwin Church", "Vasily Polenov", "John Constable", "Claude Lorrain"],
    "karanlık": ["Ivan Aivazovsky", "Caspar David Friedrich", "Rembrandt", "Arkhip Kuindzhi", "John Atkinson Grimshaw",
                 "Arnold Böcklin", "Winslow Homer", "Andreas Achenbach", "Jacob van Ruisdael", "Hubert Robert"],
    "sakin": ["Claude Monet", "Ivan Shishkin", "Osman Hamdi Bey", "Alfred Sisley", "Camille Pissarro", "Fausto Zonaro",
              "Johan Christian Dahl", "Akseli Gallen-Kallela", "Konstantin Korovin", "Hoca Ali Rıza"],
    "tutkulu": ["Ivan Aivazovsky", "Vincent van Gogh", "Winslow Homer", "Frederic Edwin Church", "Thomas Cole",
                "Ilya Repin", "Gustave Courbet", "Andreas Achenbach"],
    "düşünceli": ["Vilhelm Hammershøi", "Rembrandt", "Vincent van Gogh", "Osman Hamdi Bey", "Johannes Vermeer",
                  "Carl Larsson", "Ilya Repin", "Jean-François Millet", "Gustave Courbet", "Fausto Zonaro"]}
TABLO_YASAK = re.compile(r"(?i)nude|naked|akt|modell|bath|venus|crucif|martyr|massacre|abduct|death|dead|corpse|"
                         r"battle|danaë|danae|susanna|bather|odalisque|lucretia|sketch|drawing|etching|letter|signature|page|"
                         r"\bp\.|book|journal|обозрение|catalog|stamp|museum shop|frame|photo")


def _commons(**p) -> dict:
    return requests.get("https://commons.wikimedia.org/w/api.php", params={"format": "json", **p}, headers=H, timeout=60).json()


def tablo_sec(duygu: str, tohum: str, kullanilan: list | None = None) -> dict | None:
    """Duyguya uygun ressamdan, daha önce kullanılmamış bir tablo (binlerce sonucun rastgele bir yerinden)."""
    r = random.Random(tohum)
    kullanilan = set(kullanilan or [])
    for _ in range(6):
        ressam = r.choice(RESSAMLAR.get(duygu, RESSAMLAR["düşünceli"]))
        ara = f'deepcat:"Paintings by {ressam}" filetype:bitmap'
        try:
            top = _commons(action="query", list="search", srnamespace=6, srlimit=1, srsearch=ara)["query"]["searchinfo"]["totalhits"]
            if top < 5:
                continue
            j = _commons(action="query", list="search", srnamespace=6, srlimit=50, srsearch=ara,
                         sroffset=r.randint(0, max(0, min(top, 2000) - 50)))
            soyad = re.sub(r"[^a-z]", "", ressam.split()[-1].lower().replace("ø", "o"))
            ad = [x["title"] for x in j["query"]["search"] if not TABLO_YASAK.search(x["title"])
                  and soyad[:6] in re.sub(r"[^a-z]", "", x["title"].lower().replace("ø", "o"))
                  and x["title"] not in kullanilan]
            if not ad:
                continue
            dosya = r.choice(ad)
            ii = list(_commons(action="query", titles=dosya, prop="imageinfo", iiprop="url|extmetadata|size",
                               iiurlwidth=1600)["query"]["pages"].values())[0]["imageinfo"][0]
        except Exception:  # noqa: BLE001
            continue
        if ii.get("width", 0) < 800:
            continue
        m = ii.get("extmetadata", {})
        temiz = lambda k: re.sub(r"<[^>]+>|\s+", " ", (m.get(k) or {}).get("value", "")).strip()  # noqa: E731
        ham = re.sub(r"<[^>]+>", "  ", (m.get("ObjectName") or {}).get("value", ""))
        etiket = dict(re.findall(r'label QS:L(\w+),"([^"]+)"', ham))
        ham = etiket.get("en") or next(iter(etiket.values()), "") or re.sub(r"(?:label|title) QS:\S+", "", ham)
        parca = [p.strip(" «»\"") for p in re.split(r"\s{2,}|\n", ham) if p.strip()
                 and not p.strip().endswith(":") and not p.strip().startswith("title QS")]
        parca = [re.sub(r"^[A-Z][a-z]+:\s*", "", p) for p in parca]
        latin = [p for p in parca if re.fullmatch(r"[\x20-\x7eÀ-ÿĞğŞşİıÖöÜüÇç’'–]+", p)]
        baslik = (latin or parca or [re.sub(r"\.\w+$", "", dosya[5:])])[-1]
        baslik = re.sub(r"(?i)\s*" + re.escape(ressam) + r".*$", "", baslik)
        baslik = re.sub(r"\s*\(\d{4}\)\s*$|\s+\d{3,}$", "", baslik).strip(" -–,")
        baslik = re.sub(r"(?i)\s*(?:[-–,]|\bby\b)\s*(?:by\s+)?" + re.escape(ressam.split()[0]) + r".*$", "", baslik).strip(" -–,") or baslik
        yil = re.search(r"1[2-8]\d\d|19[0-2]\d", temiz("DateTimeOriginal") + " " + dosya)
        return {"url": ii["thumburl"], "dosya": dosya, "ad": f"{ressam}, {baslik[:90]}" + (f" ({yil.group()})" if yil else "")}
    return None


def _tablo_zemin(t: dict) -> Image.Image | None:
    try:
        b = requests.get(t["url"], headers=H, timeout=60).content
        im = Image.open(__import__("io").BytesIO(b)).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    w, h = im.size
    im = im.crop((int(w * .04), int(h * .04), int(w * .96), int(h * .96)))   # tarama kenarı/çerçeve izi gitsin
    w, h = im.size
    o = max(W / w, Hh / h)
    im = im.resize((int(w * o) + 1, int(h * o) + 1), Image.LANCZOS)
    w, h = im.size
    im = im.crop(((w - W) // 2, (h - Hh) // 2, (w - W) // 2 + W, (h - Hh) // 2 + Hh))
    im = Image.blend(Image.new("RGB", (W, Hh), (0, 0, 0)), im, 0.15)          # net ama karanlık (kullanıcı 22.12)
    golge = Image.new("L", (W, Hh), 0)
    ImageDraw.Draw(golge).ellipse((-W * 0.3, -Hh * 0.25, W * 1.3, Hh * 1.25), fill=255)
    return Image.composite(im, Image.new("RGB", (W, Hh), (0, 0, 0)), golge.filter(ImageFilter.GaussianBlur(160)))


def _font(boy: int, italik: bool = False, kalin: str = "Medium") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(KOK / "fonts" / ("Lora-Italic.ttf" if italik else "Lora.ttf")), boy)
    try:
        f.set_variation_by_name(kalin)
    except Exception:  # noqa: BLE001
        pass
    return f


def _zemin(tohum: str) -> Image.Image:
    r = random.Random(tohum)
    ust, alt = r.choice(ZEMINLER)
    img = Image.new("RGB", (W, Hh))
    px = img.load()
    for y in range(Hh):                                   # dikey geçiş
        k = y / Hh
        c = tuple(int(ust[i] + (alt[i] - ust[i]) * k) for i in range(3))
        for x in range(W):
            px[x, y] = c
    gurultu = Image.effect_noise((W, Hh), 18).convert("RGB")      # kâğıt dokusu
    img = Image.blend(img, gurultu, 0.035)
    golge = Image.new("L", (W, Hh), 0)                    # kenar kararması
    ImageDraw.Draw(golge).ellipse((-W * 0.3, -Hh * 0.25, W * 1.3, Hh * 1.25), fill=255)
    golge = golge.filter(ImageFilter.GaussianBlur(160))
    return Image.composite(img, Image.new("RGB", (W, Hh), (0, 0, 0)), golge)


def _satirla(d: ImageDraw.ImageDraw, metin: str, f, genislik: int) -> list[str]:
    satirlar, s = [], ""
    for k in metin.split():
        t = f"{s} {k}".strip()
        if d.textlength(t, font=f) <= genislik:
            s = t
        else:
            satirlar.append(s); s = k
    return satirlar + [s] if s else satirlar


def _vurgulu_yaz(d, satirlar, f, y, vurgu, satir_ara):
    """Satırları ortalı yazar; vurgu ifadelerinin kelimeleri sarı."""
    sari = set()
    for v in vurgu:
        sari |= {re.sub(r"\W", "", w).lower() for w in v.split()}
    for s in satirlar:
        x = (W - d.textlength(s, font=f)) / 2
        for k in s.split(" "):
            renk = SARI if re.sub(r"\W", "", k).lower() in sari else BEYAZ
            d.text((x, y), k, font=f, fill=renk)
            x += d.textlength(k + " ", font=f)
        y += satir_ara
    return y


def kart(s: dict, hesap: str = "") -> list[str]:
    CIKTI.mkdir(parents=True, exist_ok=True)
    taban = _tablo_zemin(s["tablo"]) if s.get("tablo") else None
    img = (taban or _zemin(s["id"])).copy(); d = ImageDraw.Draw(img)
    boy = 64
    while True:                                           # söz alana sığana kadar küçült
        f = _font(boy)
        satir = _satirla(d, f"“{s['soz']}”", f, W - 200)
        ara = int(boy * 1.45)
        if len(satir) * ara <= 760 or boy <= 36:
            break
        boy -= 3
    blok = len(satir) * ara + 40 + 50
    y = (Hh - blok) // 2 - 30
    y = _vurgulu_yaz(d, satir, f, y, s["vurgu"], ara)
    imza = "— " + s["yazar"] + (f", {s['eser']}" if s.get("eser") and s["eser"] != s["yazar"] else "")
    fi = _font(34, italik=True, kalin="Regular")
    d.text(((W - d.textlength(imza, font=fi)) / 2, y + 40), imza, font=fi, fill=GRI)
    if hesap:
        fh = _font(26, kalin="Regular")
        d.text(((W - d.textlength(hesap, font=fh)) / 2, Hh - 80), hesap, font=fh, fill=(110, 108, 100))
    p1 = str(CIKTI / f"{s['id']}_1.jpg"); img.save(p1, quality=93)

    img2 = (taban or _zemin(s["id"])).copy(); d2 = ImageDraw.Draw(img2)  # 2. sayfa: yorum
    fy = _font(50, italik=True, kalin="Regular")
    sy = _satirla(d2, s["yorum"], fy, W - 220)
    y = (Hh - len(sy) * 74) // 2
    d2.rectangle(((W - 80) // 2, y - 70, (W + 80) // 2, y - 66), fill=SARI)
    for line in sy:
        d2.text(((W - d2.textlength(line, font=fy)) / 2, y), line, font=fy, fill=BEYAZ); y += 74
    if hesap:
        d2.text(((W - d2.textlength(hesap, font=fh)) / 2, Hh - 80), hesap, font=fh, fill=(110, 108, 100))
    p2 = str(CIKTI / f"{s['id']}_2.jpg"); img2.save(p2, quality=93)
    return [p1, p2]


# ---------------------------------------------------------------- Reels (kart + müzik)
# Müzik: Pixabay'de leberch'in parçaları (kullanıcı 22.12), Pixabay İçerik Lisansı. Duyguya göre seçilir.
MUZIK = {
    "hüzünlü": ["2026/12/06/audio_59720341ea", "2026/10/28/audio_061eb1395c", "2026/10/28/audio_640e3db4d6",
                "2026/10/27/audio_05fe2402ec", "2026/10/28/audio_a39a733e7e"],
    "karanlık": ["2026/12/06/audio_4782b09174", "2026/10/29/audio_bfbba0aa94", "2026/10/28/audio_78025b32cb",
                 "2026/10/28/audio_618efdf0eb", "2026/10/26/audio_549ba3875f"],
    "sakin": ["2026/10/29/audio_5d057249c1", "2026/10/26/audio_2c41404e22", "2026/10/26/audio_15bfd28fa1",
              "2026/10/24/audio_c7121b3cf4", "2026/10/25/audio_3e8c450642"],
    "düşünceli": ["2026/10/26/audio_5b4fae95c4", "2026/10/26/audio_f5549cf90b", "2026/10/28/audio_121f414cac",
                  "2026/10/26/audio_c58e6f53a3", "2026/10/25/audio_134aba135e"],
    "umutlu": ["2026/10/24/audio_c79429ac96", "2026/10/06/audio_10f04d0151", "2026/10/27/audio_467ccd0358",
               "2026/10/28/audio_31f25d86cd"],
    "tutkulu": ["2026/10/26/audio_76b68ecb5c", "2026/10/06/audio_aac549b9fc", "2026/10/10/audio_d84664dcdc",
                "2026/10/24/audio_040c288a1b"]}


def _muzik(duygu: str, tohum: str) -> str | None:
    liste = MUZIK.get(duygu) or MUZIK["düşünceli"]
    yol = CIKTI / f"m_{tohum}.mp3"
    for m in random.Random(tohum).sample(liste, len(liste)):
        try:
            r = requests.get(f"https://cdn.pixabay.com/audio/{m}.mp3", headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            if r.ok and len(r.content) > 100_000:
                yol.write_bytes(r.content)
                return str(yol)
        except Exception:  # noqa: BLE001
            pass
    return None


def reel(s: dict, hesap: str = "") -> str:
    """9:16 video: 1. sayfa (söz) + 2. sayfa (yorum), yumuşak geçiş, duyguya uygun müzik."""
    import subprocess
    global Hh
    eski, Hh = Hh, 1920
    try:
        p1, p2 = kart(dict(s, id=s["id"] + "_r"), hesap)
    finally:
        Hh = eski
    t1 = max(7.0, min(14.0, len(s["soz"].split()) * 0.42))     # okuma süresi
    t2, gecis = 6.0, 1.0
    top = t1 + t2 - gecis
    cikti = str(CIKTI / f"{s['id']}.mp4")
    muzik = _muzik(s.get("duygu", ""), s["id"])
    k = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", str(t1), "-i", p1, "-loop", "1", "-t", str(t2), "-i", p2]
    if muzik:
        k += ["-ss", "8", "-i", muzik]
    f = (f"[0][1]xfade=transition=fade:duration={gecis}:offset={t1 - gecis},format=yuv420p,fps=30[v]")
    if muzik:
        f += f";[2:a]afade=t=in:d=1.5,afade=t=out:st={top - 2.5}:d=2.5,volume=0.8[a]"
    k += ["-filter_complex", f, "-map", "[v]"] + (["-map", "[a]", "-c:a", "aac", "-b:a", "160k"] if muzik else []) + \
         ["-t", str(top), "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", cikti]
    subprocess.run(k, check=True)
    return cikti


# ---------------------------------------------------------------- onay + paylaşım
PAYLASIM_ACIK = False   # hesap adı düzelene kadar paylaşım YOK (kullanıcı 22.12); onaylananlar sırada bekler
HESAP = os.environ.get("SOZ_HESAP", "")                  # kartın altındaki hesap adı (yeni ad gelince)
SAATLER = [13, 19, 23]                                   # TR: öğlen, akşam, gece birer Reels (kullanıcı 22.12)
BEKLEYEN_EN_COK = 3                                       # cevapsız onay isteği en çok bu kadar
ETIKET = "#kitap #alıntı #edebiyat #felsefe #şiir #kitapalıntıları #günününsözü"


def aciklama(s: dict) -> str:
    imza = "— " + s["yazar"] + (f", {s['eser']}" if s.get("eser") and s["eser"] != s["yazar"] else "")
    tema = re.sub(r"\W", "", (s.get("tema") or "").lower())
    arka = f"\n\nArka plan: {s['tablo']['ad']}" if s.get("tablo") else ""
    arka += "\nMüzik: leberch (Pixabay)"
    return f"“{s['soz']}”\n\n{imza}\n\n{s.get('yorum', '')}{arka}\n\n{ETIKET}" + (f" #{tema}" if tema else "")


def calis() -> None:
    """Her yarım saatte bir: onay cevaplarını oku, sırası gelen onaylıyı paylaş, onay stoğunu doldur."""
    sys.path.insert(0, str(KOK.parent))
    from bot import publish
    from datetime import datetime, timedelta, timezone
    simdi = datetime.now(timezone(timedelta(hours=3)))
    veri = oku()
    veri.setdefault("bekleyen", {}); veri.setdefault("hazir", []); veri.setdefault("paylasilan", [])

    for ref, karar in publish.read_decisions().items():   # 1) cevaplar
        s = veri["bekleyen"].pop(ref, None)
        if not s:
            continue
        if karar == "onay":
            veri["hazir"].append(s); print(f"✓ onaylandı: {ref}")
        else:
            print(f"✗ reddedildi: {ref}")
    for ref in [r for r, s in veri["bekleyen"].items() if time.time() - s.get("t", 0) > 3 * 86400]:
        veri["bekleyen"].pop(ref)                         # 3 gün cevapsız kalan düşer

    slot = max([h for h in SAATLER if simdi.hour >= h], default=None)   # 2) sırası gelen paylaşım
    anahtar = f"{simdi:%Y-%m-%d}-{slot}"
    if PAYLASIM_ACIK and slot is not None and veri.get("son_slot") != anahtar and veri["hazir"]:
        s = veri["hazir"].pop(0)
        try:
            kim = publish.post_reel(publish.upload_media([reel(s, HESAP)])[0], aciklama(s))   # Reels + müzik
            veri["paylasilan"].append({"id": s["id"], "tarih": f"{simdi:%Y-%m-%d %H:%M}", "ig": kim})
            veri["son_slot"] = anahtar
            print(f"✓ paylaşıldı: {s['id']} ({s['yazar']})")
        except Exception as e:  # noqa: BLE001
            veri["hazir"].insert(0, s)
            print(f"  ! paylaşılamadı: {e}")
            publish.notify(f"⚠️ Onayladığın söz paylaşılamadı, sonraki saatte yeniden denenecek: {str(e)[:200]}")

    for ref, s in veri["bekleyen"].items():               # resimle gitmiş eski istekler müzikli video olarak bir kez daha
        if not s.get("reel"):
            try:
                publish.ask_approval(ref, aciklama(s) + f"\n\n(duygu: {s['duygu']} · kaynak: {s['kaynak']})", [reel(s, HESAP)])
                s["reel"] = True
                print(f"→ müzikli video olarak yeniden gönderildi: {ref}")
            except Exception as e:  # noqa: BLE001
                print(f"  ! video yapılamadı {ref}: {e}")

    eksik = BEKLEYEN_EN_COK - len(veri["bekleyen"])       # 3) onay stoğu (hazır sıra 6'yı geçmesin)
    if len(veri["hazir"]) >= 6:
        eksik = 0
    for _ in range(max(eksik, 0)):
        s = soz_bul(veri)
        if not s:
            continue
        veri["kullanilan"].append(s["id"])
        s["t"] = time.time()
        s["tablo"] = tablo_sec(s["duygu"], s["id"], veri.setdefault("tablolar", []))
        if s["tablo"]:
            veri["tablolar"] = (veri["tablolar"] + [s["tablo"]["dosya"]])[-18:]   # 18 gönderi geçmeden tekrar yok (kullanıcı 22.12)
        ref = "s" + s["id"]
        publish.ask_approval(ref, aciklama(s) + f"\n\n(duygu: {s['duygu']} · kaynak: {s['kaynak']})", [reel(s, HESAP)])
        s["reel"] = True
        veri["bekleyen"][ref] = s
        print(f"→ onaya gönderildi: {ref} ({s['yazar']})")
    print(f"durum: bekleyen {len(veri['bekleyen'])}, hazır {len(veri['hazir'])}, paylaşılan {len(veri['paylasilan'])}")
    yaz(veri)


if __name__ == "__main__":
    if sys.argv[1:2] == ["calis"]:
        calis()
    elif sys.argv[1:2] == ["ornek"]:                       # yerel deneme: n örnek üret
        veri = oku()
        for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 3):
            s = soz_bul(veri)
            if s:
                veri["kullanilan"].append(s["id"])
                print(json.dumps(s, ensure_ascii=False), kart(s, "@hesap"))
        yaz(veri)
