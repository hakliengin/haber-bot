r"""Animasyonlu haber videosu (1080x1920, 30 fps). Kullanıcının beğendiği 19.12 özet/otomotiv videolarının şablonu.

  python -m bot.anim <klasör> --izgara   her sahneden 2 kare -> <klasör>/izgara.jpg (hızlı kontrol)
  python -m bot.anim <klasör>            tam video -> <klasör>/video.mp4

Klasörde: metin.txt (okunacak metin, paragraflar boş satırla), sahneler.json, isteğe bağlı ses.wav + kelimeler.json
(yoksa süreler tahmin edilir: ızgara denemesi için), foto/<ad>.jpg (kisi öğeleri).
Sahne dili docs/claude_video.md'de anlatılır.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H, FPS = 1080, 1920, 30
MX, MY = 540, 850                      # haritanın ekrandaki merkezi (altyazının üstü)
ROOT = Path(__file__).resolve().parent.parent
HARITA = ROOT / "assets" / "maps" / "ulkeler.geojson"      # Natural Earth 1:50m, kamu malı
FONTS = ROOT / "assets" / "fonts"
R = {"zemin": "#EFE6D3", "deniz": "#CFC2A6", "kara": "#F6F0E2", "sinir": "#B9AA8B", "kirmizi": "#B4452C",
     "zeytin": "#7F8B4C", "hardal": "#D09A3A", "kum": "#DCCBA3", "murekkep": "#221C17", "beyaz": "#FFFFFF",
     "gri": "#9A8F7E", "koyu": "#5A4636", "mavi": "#3F6E8C", "mor": "#6B4C7A", "turuncu": "#D9772B"}
AB = ["Germany", "France", "Italy", "Spain", "Poland", "Netherlands", "Belgium", "Luxembourg", "Austria", "Czechia",
      "Slovakia", "Hungary", "Romania", "Bulgaria", "Greece", "Croatia", "Slovenia", "Portugal", "Ireland", "Denmark",
      "Sweden", "Finland", "Estonia", "Latvia", "Lithuania", "Malta", "Cyprus"]
GRUP = {"AB": AB}                      # boya/ulkeler içinde "AB" yazmak yeter
SFX_VOL = 0.12                         # efektler sesin altında, kısık kalsın


def ac(L):
    return [y for x in L for y in GRUP.get(x, [x])]


def rgb(s):
    s = R.get(s, s)
    return tuple(int(s.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


@lru_cache(None)
def font(b, kalin=True):
    return ImageFont.truetype(str(FONTS / ("Inter-Bold.otf" if kalin else "Inter-SemiBold.otf")), b)


def sade(s):
    return re.findall(r"\w+", s.replace("İ", "i").replace("I", "ı").lower())


def yum(x):
    u = min(1, max(0, x))
    return u * u * (3 - 2 * u)


# ---------- zaman: metin kelimeleri <- ses kelime zamanları (yoksa tahmin)
def tahmini_kelimeler(metin: str) -> list[dict]:
    K, t = [], 0.4
    for par in [p for p in re.split(r"\n\s*\n", metin) if p.strip()]:
        for w in par.split():
            d = 0.08 + 0.062 * len(w)
            K.append({"k": w, "b": t, "s": t + d}); t += d + (0.28 if w[-1] in ".?!" else 0.12 if w[-1] in ",:" else 0.03)
        t += 0.5
    return K


def hizala(d: Path):
    metin = (d / "metin.txt").read_text(encoding="utf-8-sig")
    soz = metin.split()
    kf = d / "kelimeler.json"
    K = json.loads(kf.read_text(encoding="utf-8-sig")) if kf.exists() else tahmini_kelimeler(metin)
    K = [k for k in K if sade(k["k"])]
    a, b = ["".join(sade(x)) for x in soz], ["".join(sade(k["k"])) for k in K]
    bas, son = [None] * len(a), [None] * len(a)
    for i, j, n in difflib.SequenceMatcher(None, a, b, False).get_matching_blocks():
        for x in range(n):
            bas[i + x], son[i + x] = K[j + x]["b"], K[j + x]["s"]
    i = 0
    while i < len(a):                  # eşleşmeyenleri aradaki süreye yay
        if bas[i] is not None:
            i += 1; continue
        j = i
        while j < len(a) and bas[j] is None:
            j += 1
        t0 = son[i - 1] if i else 0
        t1 = bas[j] if j < len(a) else K[-1]["s"]
        for x in range(i, j):
            bas[x] = t0 + (t1 - t0) * (x - i) / (j - i); son[x] = t0 + (t1 - t0) * (x - i + 1) / (j - i)
        i = j
    return soz, a, bas, son


def altyazilar(soz, a, bas, son, rakam):
    J, i = [], 0
    esle = [("".join(sade(k)), len(k.split()), v) for k, v in rakam]
    while i < len(soz):
        for k, n, v in esle:
            if "".join(a[i:i + n]).startswith(k) and len(a[i:i + n]) == n:
                ek = soz[i + n - 1]; nok = ek[-1] if ek[-1] in ".,:?" else ""
                J.append([v + nok, bas[i], son[i + n - 1]]); i += n; break
        else:
            J.append([soz[i], bas[i], son[i]]); i += 1
    P, cur = [], []

    def uz(p):
        return len(" ".join(x[0] for x in p))
    for s in J:                        # önce noktalama, sonra uzun parçayı eşit böl
        cur.append(s)
        if s[0][-1] in ".?:!" or (s[0][-1] == "," and uz(cur) > 24) or s is J[-1]:
            n = max(1, math.ceil(uz(cur) / 48))
            for k in range(n, 0, -1):
                hedef = uz(cur) / k
                j = min(range(1, len(cur) - k + 2), key=lambda j: abs(uz(cur[:j]) - hedef))
                P.append(cur[:j]); cur = cur[j:]
            cur = []
    C = [[" ".join(x[0] for x in p), p[0][1], p[-1][2]] for p in P if p]
    for x, y in zip(C, C[1:]):
        x[2] = y[1] if y[1] - x[2] < 0.7 else x[2] + 0.3
    C[-1][2] += 1
    return C


# ---------- harita (her karede vektör)
def merc(lon, lat):
    return math.radians(lon), math.log(math.tan(math.pi / 4 + math.radians(max(-80, min(82, lat))) / 2))


@lru_cache(None)
def dunya():
    U: dict[str, list] = {}
    for f in json.loads(HARITA.read_text(encoding="utf-8-sig"))["features"]:
        g = f["geometry"]
        if not g:
            continue
        P = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
        hs = []
        for p in P:
            for h in p:
                n = np.radians(np.array(h, float)[:, :2])
                n[:, 1] = np.log(np.tan(np.pi / 4 + np.clip(n[:, 1], -1.4, 1.43) / 2))
                hs.append(n)
        for ad in {f["properties"].get("NAME"), f["properties"].get("NAME_TR"), f["properties"].get("ISO_A3")}:
            if ad:
                U.setdefault(str(ad), hs)
    return U


class Kamera:
    def __init__(s, k, u):
        (a, b, c), (d, e, f) = k[0], k[-1]; u = yum(u)
        s.g = c * (f / c) ** u; s.x, s.y = merc(a + (d - a) * u, b + (e - b) * u); s.o = W / math.radians(s.g)

    def px(s, lon, lat):
        x, y = merc(lon, lat)
        return MX + (x - s.x) * s.o, MY - (y - s.y) * s.o

    def halka(s, n):
        p = np.column_stack([MX + (n[:, 0] - s.x) * s.o, MY - (n[:, 1] - s.y) * s.o])
        lo, hi = p.min(0), p.max(0)
        if hi[0] < 0 or lo[0] > W or hi[1] < 0 or lo[1] > H:
            return None
        q = np.round(np.clip(p, -8000, 9000) * 8).astype(np.int32); tut = np.ones(len(q), bool)
        tut[1:] = np.abs(np.diff(q // 6, axis=0)).sum(1) > 0
        q = q[tut]
        return q if len(q) > 2 else None


def harita(kam, boya):
    U = dunya(); im = np.full((H, W, 3), rgb("deniz"), np.uint8)
    sinir, goruldu = [], set()
    for ad, hs in U.items():
        if id(hs) in goruldu:          # aynı ülke 3 adla kayıtlı (NAME, NAME_TR, ISO)
            continue
        goruldu.add(id(hs))
        q = [x for x in map(kam.halka, hs) if x is not None]
        if not q:
            continue
        c = rgb("kara")
        for a in (ad, *[k for k, v in U.items() if v is hs]):
            if a in boya:
                r, al = boya[a]; c = tuple(int(x * al + y * (1 - al)) for x, y in zip(rgb(r), rgb("kara"))); break
        cv2.fillPoly(im, q, c, cv2.LINE_AA, 3)
        sinir += q
    cv2.polylines(im, sinir, True, rgb("sinir"), 2, cv2.LINE_AA, 3)
    return im


@lru_cache(None)
def doku():
    """Haritasız sahnelerin arka planı: çok soluk, yavaş kayan Türkiye silueti (ekran hiç boş durmasın)."""
    kam = Kamera([[35, 39, 26], [35, 39, 26]], 1)
    im = np.full((H, W, 3), rgb("zemin"), np.uint8)
    q = [x for x in map(kam.halka, dunya().get("Turkey", [])) if x is not None]
    c = tuple(int(a * 0.07 + b * 0.93) for a, b in zip(rgb("kirmizi"), rgb("zemin")))
    cv2.fillPoly(im, q, c, cv2.LINE_AA, 3)
    return Image.fromarray(im)


# ---------- ikonlar (100x100 birim)
@lru_cache(None)
def ikon(ad, boy, aynala=False):
    S = 4 * boy / 100; im = Image.new("RGBA", (4 * boy, 4 * boy)); d = ImageDraw.Draw(im)
    M, K, HR, Z, KR, KY, G, MV = (rgb(x) for x in ("murekkep", "kirmizi", "hardal", "zeytin", "beyaz", "koyu", "gri", "mavi"))
    KUM = rgb("kum")

    def k(x0, y0, x1, y1, c, r=0):
        d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], r * S, c)

    def e(x, y, r, c):
        d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], c)

    def p(c, *q):
        d.polygon([(x * S, y * S) for x, y in q], c)

    def l(c, w, *q):
        d.line([(x * S, y * S) for x, y in q], c, int(w * S), joint="curve")

    def teker(x, y, r):
        e(x, y, r, M); e(x, y, r * .45, G)

    def tx(x, y, s, c, b):
        d.text((x * S, y * S), s, font=font(int(b * S)), fill=c, anchor="mm")
    if ad == "gemi":
        p(M, (4, 62), (96, 62), (84, 84), (16, 84)); k(70, 38, 86, 62, KR); k(73, 43, 83, 49, KY)
        for i, c in enumerate((K, HR, Z)):
            k(14 + i * 18, 46, 30 + i * 18, 62, c, 1)
        for i, c in enumerate((HR, K)):
            k(22 + i * 18, 30, 38 + i * 18, 46, c, 1)
    elif ad == "tir":
        k(2, 30, 64, 70, HR, 2); k(67, 42, 96, 70, K, 4); k(80, 46, 93, 57, KR, 2); k(2, 68, 96, 74, M)
        for x in (16, 30, 80):
            teker(x, 76, 8)
    elif ad == "ucak":
        p(KY, (40, 48), (58, 48), (40, 88), (30, 88)); p(KY, (42, 46), (58, 46), (44, 14), (34, 14)); k(8, 40, 92, 56, KR, 8)
        p(K, (8, 46), (20, 44), (10, 22), (2, 22))
        for i in range(5):
            e(34 + i * 9, 46, 2.2, KY)
        k(8, 53, 92, 56, K, 1)
    elif ad in ("araba", "araba_k"):
        c = {"araba": HR, "araba_k": K}[ad]
        p(c, (22, 48), (34, 28), (66, 28), (82, 48)); k(4, 46, 96, 70, c, 9)
        p(KR, (28, 47), (37, 33), (49, 33), (49, 47)); p(KR, (53, 47), (53, 33), (64, 33), (74, 47)); teker(24, 70, 11); teker(76, 70, 11)
    elif ad == "fabrika":
        k(12, 18, 22, 60, KY); k(28, 26, 38, 60, KY); p(K, (6, 56), (34, 40), (34, 56), (62, 40), (62, 56), (94, 40), (94, 88), (6, 88))
        for i in range(4):
            k(14 + i * 20, 64, 26 + i * 20, 74, KR, 1)
    elif ad == "sandik":
        k(12, 40, 88, 92, KY, 4); k(6, 34, 94, 46, M, 3); k(30, 38, 70, 42, HR, 1); k(36, 58, 64, 78, KR, 2); l(K, 5, (42, 68), (48, 74), (59, 62))
    elif ad == "zarf":
        k(10, 24, 90, 76, KR, 4); l(KY, 3, (12, 27), (50, 54), (88, 27))
        d.rounded_rectangle([10 * S, 24 * S, 90 * S, 76 * S], 4 * S, None, KY, int(3 * S))
    elif ad in ("kisi", "kisi2"):
        c = K if ad == "kisi" else Z; e(50, 28, 17, c); d.pieslice([16 * S, 50 * S, 84 * S, 138 * S], 180, 360, c)
    elif ad == "gazete":
        k(12, 6, 88, 94, KR, 3); k(12, 6, 88, 20, KY, 3); k(20, 27, 52, 52, HR, 1)
        for y in (28, 37, 46):
            k(57, y, 80, y + 4, G, 1)
        for y in (59, 68, 77, 85):
            k(20, y, 80 - (y % 3) * 8, y + 4, G, 1)
    elif ad == "robot":
        l(M, 4, (50, 22), (50, 8)); e(50, 8, 6, K); k(16, 22, 84, 80, KY, 12); e(36, 46, 8, KR); e(64, 46, 8, KR)
        e(36, 46, 3.5, M); e(64, 46, 3.5, M); k(34, 63, 66, 69, HR, 2); k(6, 40, 14, 62, M, 3); k(86, 40, 94, 62, M, 3)
    elif ad == "koltuk":
        k(28, 6, 60, 22, KY, 7); k(24, 22, 64, 66, K, 9); k(24, 60, 86, 78, K, 8); k(34, 78, 42, 92, M); k(70, 78, 78, 92, M)
    elif ad == "lastik":
        e(50, 50, 44, M); e(50, 50, 27, G); e(50, 50, 8, M)
        for i in range(5):
            l(M, 5, (50, 50), (50 + 26 * math.cos(i * 1.2566), 50 + 26 * math.sin(i * 1.2566)))
    elif ad in ("para", "lira", "dolar", "euro"):
        e(50, 50, 44, KY); e(50, 50, 39, HR); e(50, 50, 30, KUM)
        tx(50, 52, {"para": "₺", "lira": "₺", "dolar": "$", "euro": "€"}[ad], KY, 44)
    elif ad == "disli":
        for i in range(8):
            a = i * math.pi / 4; l(KY, 17, (50, 50), (50 + 44 * math.cos(a), 50 + 44 * math.sin(a)))
        e(50, 50, 33, KY); e(50, 50, 14, rgb("zemin"))
    elif ad == "tamam":
        e(50, 50, 46, Z); l(KR, 11, (28, 52), (44, 68), (73, 36))
    elif ad == "simdi":
        e(50, 50, 46, HR); e(50, 50, 18, KR)
    elif ad == "bos":
        e(50, 50, 46, G); e(50, 50, 36, rgb("zemin"))
    elif ad == "terazi":
        k(46, 14, 54, 84, KY, 2); k(26, 82, 74, 92, KY, 3); l(KY, 5, (12, 26), (88, 26)); e(50, 14, 7, HR)
        for x in (18, 82):
            l(G, 2.5, (x, 26), (x - 12, 56)); l(G, 2.5, (x, 26), (x + 12, 56)); d.chord([(x - 16) * S, 44 * S, (x + 16) * S, 70 * S], 0, 180, HR)
    elif ad == "meclis":
        p(K, (6, 34), (50, 8), (94, 34)); k(8, 34, 92, 40, KY)
        for i in range(5):
            k(14 + i * 16, 42, 22 + i * 16, 80, KR, 1)
        k(6, 80, 94, 92, KY, 2)
    elif ad == "mikrofon":
        k(38, 8, 62, 56, KY, 12); k(42, 14, 58, 50, G, 8); d.arc([26 * S, 30 * S, 74 * S, 72 * S], 0, 180, KY, int(5 * S))
        k(47, 72, 53, 86, KY); k(32, 86, 68, 92, KY, 3)
    elif ad == "ev":
        p(K, (6, 48), (50, 10), (94, 48)); k(16, 46, 84, 90, KR); k(42, 62, 58, 90, KY, 2); k(22, 54, 36, 68, MV, 1); k(64, 54, 78, 68, MV, 1)
    elif ad == "hastane":
        k(10, 20, 90, 92, KR, 4); d.rounded_rectangle([10 * S, 20 * S, 90 * S, 92 * S], 4 * S, None, G, int(3 * S))
        k(42, 30, 58, 70, K); k(30, 42, 70, 58, K)
    elif ad == "okul":
        p(HR, (4, 40), (50, 12), (96, 40)); k(12, 40, 88, 90, KR); k(42, 62, 58, 90, KY)
        for x in (20, 66):
            k(x, 50, x + 14, 62, MV, 1)
        e(50, 30, 6, KR)
    elif ad == "top":
        e(50, 50, 44, M); e(50, 50, 40, KR); p(M, (50, 34), (63, 44), (58, 60), (42, 60), (37, 44))
        for a in range(5):
            x, y = 50 + 34 * math.cos(a * 1.2566 - 1.57), 50 + 34 * math.sin(a * 1.2566 - 1.57); e(x, y, 7, M)
    elif ad == "polis":
        p(MV, (50, 6), (88, 20), (82, 60), (50, 94), (18, 60), (12, 20)); p(KR, (50, 22), (55, 40), (74, 40), (59, 51), (64, 70), (50, 59), (36, 70), (41, 51), (26, 40), (45, 40))
    elif ad == "uyari":
        p(HR, (50, 6), (96, 90), (4, 90)); k(46, 32, 54, 64, M, 2); e(50, 76, 5, M)
    elif ad in ("artis", "dusus"):
        k(8, 86, 92, 90, KY); y = (70, 52, 60, 30) if ad == "artis" else (30, 50, 40, 70)
        for i, h in enumerate((34, 48, 62, 78)):
            hh = h if ad == "artis" else 112 - h
            k(12 + i * 20, 86 - hh * .7, 26 + i * 20, 86, G, 1)
        c = K if ad == "artis" else Z
        l(c, 6, (14, y[0]), (38, y[1]), (58, y[2]), (84, y[3]))
        if ad == "artis":
            p(c, (92, 22), (74, 24), (88, 38))
        else:
            p(c, (92, 78), (74, 76), (88, 62))
    elif ad == "belge":
        k(18, 6, 82, 94, KR, 3); d.rounded_rectangle([18 * S, 6 * S, 82 * S, 94 * S], 3 * S, None, G, int(3 * S))
        for y in (22, 34, 46, 58):
            k(28, y, 72, y + 5, G, 1)
        l(MV, 4, (30, 78), (40, 70), (48, 80), (60, 72), (70, 76))
    elif ad == "takvim":
        k(8, 16, 92, 92, KR, 6); k(8, 16, 92, 36, K, 6); k(8, 30, 92, 36, K)
        for x in (26, 74):
            k(x - 3, 8, x + 3, 24, KY, 2)
        for i in range(3):
            for j in range(4):
                k(16 + j * 19, 44 + i * 15, 28 + j * 19, 53 + i * 15, G, 1)
    elif ad == "saat":
        e(50, 50, 44, KY); e(50, 50, 38, KR); l(KY, 6, (50, 50), (50, 24)); l(K, 5, (50, 50), (68, 58)); e(50, 50, 5, KY)
    elif ad == "ates":
        p(K, (50, 4), (78, 40), (84, 66), (50, 96), (16, 66), (24, 38), (36, 52)); p(HR, (50, 40), (66, 62), (50, 90), (34, 62))
    elif ad == "damla":
        p(MV, (50, 6), (78, 52), (22, 52)); e(50, 62, 28, MV); e(42, 62, 7, KR)
    elif ad == "gunes":
        for i in range(8):
            a = i * math.pi / 4; l(HR, 6, (50 + 30 * math.cos(a), 50 + 30 * math.sin(a)), (50 + 46 * math.cos(a), 50 + 46 * math.sin(a)))
        e(50, 50, 24, HR)
    elif ad == "kalkan":
        p(Z, (50, 6), (88, 20), (82, 60), (50, 94), (18, 60), (12, 20)); l(KR, 9, (32, 50), (46, 64), (70, 36))
    elif ad == "anlasma":
        k(10, 40, 46, 60, HR, 8); k(54, 40, 90, 60, MV, 8); e(50, 50, 16, KUM); l(KY, 4, (40, 46), (60, 54)); l(KY, 4, (40, 54), (60, 46))
    elif ad == "bayrak":
        k(10, 6, 16, 94, KY, 2); k(16, 10, 88, 54, K, 2); e(46, 32, 13, KR); e(50, 32, 10.5, K)
        p(KR, (62, 25), (64, 30), (69, 30), (65, 33), (67, 38), (62, 35), (58, 38), (60, 33), (56, 30), (61, 30))
    elif ad == "tel":
        k(26, 4, 74, 96, M, 9); k(30, 12, 70, 82, MV, 3); e(50, 89, 3.5, G)
    elif ad == "bilgisayar":
        k(10, 12, 90, 66, M, 4); k(15, 17, 85, 61, MV, 2); p(KY, (2, 74), (98, 74), (92, 84), (8, 84))
    elif ad == "insanlar":
        for x, c in ((28, Z), (72, MV), (50, K)):
            e(x, 30 + (6 if x != 50 else 0), 13, c); d.pieslice([(x - 24) * S, (52 + (6 if x != 50 else 0)) * S, (x + 24) * S, 122 * S], 180, 360, c)
    else:
        raise SystemExit(f"ikon yok: {ad}")
    im = im.resize((boy, boy), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if aynala else im


IKONLAR = ("gemi tir ucak araba araba_k fabrika sandik zarf kisi kisi2 gazete robot koltuk lastik para lira dolar euro disli "
           "tamam simdi bos terazi meclis mikrofon ev hastane okul top polis uyari artis dusus belge takvim saat ates damla "
           "gunes kalkan anlasma bayrak tel bilgisayar insanlar").split()


def yapistir(im, sp, x, y, al=1.0, olcek=1.0):
    if al <= 0 or olcek <= .02:
        return
    if olcek != 1:
        sp = sp.resize((max(1, int(sp.width * olcek)), max(1, int(sp.height * olcek))), Image.BILINEAR)
    m = sp.getchannel("A")
    if al < 1:
        m = m.point(lambda v: int(v * al))
    im.paste(sp, (int(x - sp.width / 2), int(y - sp.height / 2)), m)


@lru_cache(512)
def yazi(metin, boy, renk="murekkep", kutu=None, al=255, en=920):
    f = font(boy); satir = [""]
    for parca in metin.split("\n"):
        if satir[-1]:
            satir.append("")
        for w in parca.split():
            y = (satir[-1] + " " + w).strip()
            if f.getlength(y) > en and satir[-1]:
                satir.append(w)
            else:
                satir[-1] = y
    if len(satir) == 2 and "\n" not in metin and len(metin.split()) > 1:          # iki satırı dengele
        w = metin.split()
        i = min(range(1, len(w)), key=lambda i: abs(f.getlength(" ".join(w[:i])) - f.getlength(" ".join(w[i:]))))
        satir = [" ".join(w[:i]), " ".join(w[i:])]
    g = int(max(map(f.getlength, satir))); sy = int(boy * 1.24)
    px, py = (int(boy * .55), int(boy * .28)) if kutu else (6, 6)
    im = Image.new("RGBA", (g + 2 * px, sy * len(satir) + 2 * py)); d = ImageDraw.Draw(im)
    if kutu:
        d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], boy * .3, rgb(kutu) + (al,))
    for i, s in enumerate(satir):
        d.text((im.width / 2, py + sy * (i + .5)), s, font=f, fill=rgb(renk) + (255,), anchor="mm")
    return im


@lru_cache(64)
def portre(yol, boy, renk):
    """Kişi fotoğrafı: yuvarlak, kenarlıklı. Fotoğraf yoksa kişi ikonu."""
    im = Image.new("RGBA", (boy, boy)); d = ImageDraw.Draw(im)
    d.ellipse([0, 0, boy - 1, boy - 1], rgb(renk))
    p = Path(yol)
    if p.exists():
        f = Image.open(p).convert("RGB")
        w, h = f.size; s = min(w, h)
        f = f.crop(((w - s) // 2, max(0, int((h - s) * 0.15)), (w - s) // 2 + s, max(0, int((h - s) * 0.15)) + s))
        f = ImageOps.fit(f, (boy - 20, boy - 20), Image.LANCZOS)
        m = Image.new("L", f.size, 0); ImageDraw.Draw(m).ellipse([0, 0, f.width - 1, f.height - 1], 255)
        im.paste(f, (10, 10), m)
    else:
        d.ellipse([10, 10, boy - 11, boy - 11], rgb("kum"))
        ik = ikon("kisi", int(boy * .7)); im.paste(ik, ((boy - ik.width) // 2, int(boy * .2)), ik)
    return im


def carpi(im, x, y, b, u):
    d = ImageDraw.Draw(im); b *= .5
    for c, w in (("beyaz", .52), ("kirmizi", .3)):
        for i, (a, e) in enumerate((((-1, -1), (1, 1)), ((1, -1), (-1, 1)))):
            v = min(1, max(0, u * 2 - i))
            if v:
                d.line([x + a[0] * b, y + a[1] * b, x + a[0] * b + (e[0] - a[0]) * b * v, y + a[1] * b + (e[1] - a[1]) * b * v], rgb(c), int(b * w))


def yol_noktalari(o, kam):
    p = o["yol"]
    if o.get("yay"):
        (x0, y0), (x1, y1) = kam.px(*p[0]), kam.px(*p[-1])
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 - abs(o["yay"]) * math.hypot(x1 - x0, y1 - y0)
        return [((1 - u) ** 2 * x0 + 2 * u * (1 - u) * cx + u * u * x1, (1 - u) ** 2 * y0 + 2 * u * (1 - u) * cy + u * u * y1)
                for u in np.linspace(0, 1, 60)]
    q = np.array([kam.px(*x) for x in p])
    for _ in range(3):
        q = np.vstack([q[:1], np.stack([q[:-1] * .75 + q[1:] * .25, q[:-1] * .25 + q[1:] * .75], 1).reshape(-1, 2), q[-1:]])
    m = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]; u = np.linspace(0, m[-1], 120)
    return list(zip(np.interp(u, m, q[:, 0]), np.interp(u, m, q[:, 1])))


def sayi(v, ondalik):
    s = f"{v:,.{ondalik}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")       # Türkçe: 1.234,56


# ---------- kare
def kare(V, t, d_klasor):
    S = V["sahneler"]
    i = max([k for k, s in enumerate(S) if s["t0"] <= t] or [0]); s = S[i]; y = t - s["t0"]
    u = y / max(.1, s["t1"] - s["t0"]); kam = None
    if s.get("kamera"):
        kam = Kamera(s["kamera"], min(1, u * 1.25))
        b = {a: (r, 1) for g, r in s.get("boya", {}).items() for a in ac([g])}
        for o in s["ogeler"]:
            if o["tip"] == "boya" and t >= o["T"]:
                for j, a in enumerate(ac(o["ulkeler"])):
                    al = yum((t - o["T"] - j * o.get("ara", 0)) / .5)
                    if al:
                        b[a] = (o["renk"], al)
        im = Image.fromarray(harita(kam, b))
    else:
        bg = doku(); dx = int(60 * math.sin(t / 9)); dy = int(30 * math.cos(t / 11))
        im = Image.new("RGB", (W, H), rgb("zemin")); im.paste(bg, (dx, dy))
    d = ImageDraw.Draw(im)
    for o in s["ogeler"]:
        g = t - o["T"]
        if g < 0 or o["tip"] == "boya" or t > o["B"] + .3:
            continue
        al = min(yum(g / .3), 1 - yum((t - o["B"]) / .3)) * (1 - .78 * yum((t - o["SL"]) / .5))
        zip_ = .6 + .4 * yum(g / .25)
        if "yer" in o and kam:
            x, yy = kam.px(*o["yer"])
        else:
            x, yy = o.get("xy", (540, 900)) if o["tip"] not in ("cizgi", "rota") else (0, 0)
        tip = o["tip"]
        if tip == "ikon":
            if "kay" in o:
                v = yum(g / o.get("sure", 1.2)); x += o["kay"][0] * v; yy += o["kay"][1] * v
            yapistir(im, ikon(o["ad"], o.get("boy", 200), o.get("ayna", False)), x, yy, al, zip_)
        elif tip == "yazi":
            yapistir(im, yazi(o["metin"], o.get("boy", 56), o.get("renk", "murekkep"), o.get("kutu")), x, yy, al, zip_)
        elif tip == "nokta":
            r = 15 * zip_; h = (g % 1.6) / 1.6
            d.ellipse([x - r - 34 * h, yy - r - 34 * h, x + r + 34 * h, yy + r + 34 * h], None, rgb("murekkep"), max(1, int(5 * (1 - h))))
            d.ellipse([x - r, yy - r, x + r, yy + r], rgb(o.get("renk", "murekkep")), rgb("beyaz"), 4)
            if o.get("ad"):
                sp = yazi(o["ad"], o.get("boy", 46), "beyaz", "murekkep"); yon = o.get("yon", "sag")
                dx, dy = {"sag": (sp.width / 2 + 34, 0), "sol": (-sp.width / 2 - 34, 0), "ust": (0, -70), "alt": (0, 70)}[yon]
                yapistir(im, sp, x + dx, yy + dy, al)
        elif tip == "rota" and kam:
            q = yol_noktalari(o, kam); v = yum(g / o.get("sure", 3)); n = max(2, int(len(q) * v)); son = q[n - 1]
            for a in range(0, len(q) - 2, 4):
                d.line([q[a], q[a + 1]], rgb("gri"), 5)
            d.line(q[:n], rgb("beyaz"), 15, "curve"); d.line(q[:n], rgb(o.get("renk", "kirmizi")), 8, "curve")
            if o.get("ikon"):
                yapistir(im, ikon(o["ikon"], o.get("boy", 130), son[0] < q[max(0, n - 12)][0] - 2), son[0], son[1] - o.get("boy", 130) * .22, al)
        elif tip == "cizgi":
            (x0, y0), (x1, y1) = o["xy"]; v = yum(g / .5)
            c = tuple(int(a * al + b * (1 - al)) for a, b in zip(rgb(o.get("renk", "koyu")), rgb("zemin")))
            d.line([x0, y0, x0 + (x1 - x0) * v, y0 + (y1 - y0) * v], c, 9)
        elif tip == "carpi":
            carpi(im, x, yy, o.get("boy", 180), g / .35)
        elif tip == "kisi":
            boy = o.get("boy", 380)
            yapistir(im, portre(str(d_klasor / "foto" / f"{o.get('foto', '-')}.jpg"), boy, o.get("renk", "kirmizi")), x, yy, al, zip_)
            if o.get("ad"):
                yapistir(im, yazi(o["ad"], o.get("ad_boy", 58), "beyaz", "murekkep"), x, yy + boy / 2 + 30, al)
            if o.get("alt"):
                yapistir(im, yazi(o["alt"], 40, "koyu"), x, yy + boy / 2 + 100, al)
        elif tip == "alinti":
            boy, en = o.get("boy", 56), o.get("en", 880)
            kel = o["metin"].split(); v = yum(g / o.get("sure", max(1.0, len(kel) * .28)))
            n = max(1, math.ceil(len(kel) * v))
            tam = yazi("“" + o["metin"] + "”", boy, "murekkep", None, 255, en)       # kutu boyu baştan sabit
            parca_ = yazi("“" + " ".join(kel[:n]) + ("”" if n == len(kel) else ""), boy, "murekkep", None, 255, en)
            px_ = int(boy * .7)
            kt = Image.new("RGBA", (tam.width + 2 * px_, tam.height + px_)); dk = ImageDraw.Draw(kt)
            dk.rounded_rectangle([0, 0, kt.width - 1, kt.height - 1], boy * .3, rgb("beyaz") + (238,))
            dk.rounded_rectangle([0, 0, 14, kt.height - 1], 6, rgb(o.get("renk", "kirmizi")) + (255,))
            kt.paste(parca_, ((kt.width - parca_.width) // 2, px_ // 2), parca_)
            yapistir(im, kt, x, yy, al)
        elif tip == "sayac":
            v = yum(g / o.get("sure", 1.6)); deger = o["bas"] + (o["son"] - o["bas"]) * v
            m = f"{o.get('on', '')}{sayi(deger, o.get('ondalik', 0))}{o.get('ek', '')}"
            yapistir(im, yazi(m, o.get("boy", 120), o.get("renk", "kirmizi"), o.get("kutu")), x, yy, al)
        elif tip == "damga":
            v = yum(g / .35); olc = 1.8 - .8 * v
            sp = yazi(o["metin"], o.get("boy", 90), "beyaz", o.get("renk", "kirmizi")).rotate(o.get("aci", -8), Image.BICUBIC, expand=True)
            yapistir(im, sp, x, yy, al * min(1, v * 1.5), olc)
        elif tip == "cubuk":
            veri, en, yuk = o["veri"], o.get("en", 820), o.get("yuk", 520)
            mx = max(abs(v_[1]) for v_ in veri) or 1; n = len(veri); gw = en / n
            for j, (et, val) in enumerate(veri):
                v = yum((g - j * .35) / .8)
                if v <= 0:
                    continue
                h = yuk * abs(val) / mx * v; x0 = x - en / 2 + j * gw + gw * .18; x1 = x0 + gw * .64
                c = rgb(o.get("renkler", [o.get("renk", "kirmizi")] * n)[j] if isinstance(o.get("renkler"), list) else o.get("renk", "kirmizi"))
                d.rounded_rectangle([x0, yy + yuk / 2 - h, x1, yy + yuk / 2], 8, c)
                yapistir(im, yazi(f"{o.get('on', '')}{sayi(val * v, o.get('ondalik', 0))}{o.get('ek', '')}", o.get("boy", 46)), (x0 + x1) / 2, yy + yuk / 2 - h - 40, v)
                yapistir(im, yazi(str(et), o.get("boy", 46) - 6, "koyu"), (x0 + x1) / 2, yy + yuk / 2 + 40, v)
            d.line([x - en / 2, yy + yuk / 2, x + en / 2, yy + yuk / 2], rgb("koyu"), 4)
        elif tip == "adimlar":
            ad_ = o["adimlar"]; ara = o.get("ara", 200); aktif = o.get("aktif", len(ad_))
            x0, y0 = o.get("xy", (200, 520))
            for j, et in enumerate(ad_):
                v = yum((g - j * .5) / .4)
                if v <= 0:
                    continue
                yj = y0 + j * ara
                if j:
                    d.line([x0, yj - ara + 70, x0, yj - ara + 70 + (ara - 140) * v], rgb("koyu"), 8)
                ik = "tamam" if j < aktif else "simdi" if j == aktif else "bos"
                yapistir(im, ikon(ik, 120), x0, yj, v, .6 + .4 * v)
                sp = yazi(et, o.get("boy", 54), en=W - x0 - 140)
                yapistir(im, sp, x0 + 90 + sp.width / 2, yj, v)
    if s.get("baslik"):
        yapistir(im, yazi(s["baslik"], 50, "beyaz", "kirmizi"), 540, 250, yum(y / .3))
    for m, a, b in V["alt"]:
        if a <= t < b:
            yapistir(im, yazi(m, 60, "beyaz", "murekkep", 225, 860), 540, 1440); break
    yapistir(im, yazi("Haber Var", 34, "koyu"), 540, 1800, .8)
    return im


def bul_fn(a, bas):
    def bul(ifade, i0):
        p, _, ek = ifade.partition("|"); k = [x for x in ("".join(sade(w)) for w in p.split()) if x]
        for i in range(i0, len(a) - len(k) + 1):
            if a[i:i + len(k)] == k:
                return i, bas[i] + float(ek or 0)
        raise SystemExit(f"HATA metinde yok (sırayla aranır): {ifade!r}")
    return bul


def hazirla(d: Path):
    soz, a, bas, son = hizala(d)
    V = json.loads((d / "sahneler.json").read_text(encoding="utf-8-sig")); V["sure"] = son[-1] + 1.0; imlec = 0
    bul = bul_fn(a, bas)
    for s in V["sahneler"]:
        imlec, s["t0"] = bul(s["bas"], imlec); s["i"] = imlec
    V["sahneler"][0]["t0"] = 0
    for s, n in zip(V["sahneler"], V["sahneler"][1:] + [{"t0": V["sure"] + 1}]):
        s["t1"] = min(n["t0"], V["sure"])

        def z(o, k, y):
            return bul(o[k], s["i"])[1] if k in o else y
        for o in s.setdefault("ogeler", []):
            if o["tip"] == "ikon" and o.get("ad") not in IKONLAR:
                raise SystemExit(f"HATA ikon yok: {o.get('ad')!r}. Olanlar: {' '.join(IKONLAR)}")
            o["T"] = z(o, "t", s["t0"]); o["B"] = z(o, "bit", 1e9); o["SL"] = z(o, "soluk", 1e9)
            if not s["t0"] - .01 <= o["T"] < s["t1"]:
                raise SystemExit(f"HATA öğe sahne dışında: sahne {s['bas']!r} / öğe t={o.get('t')!r}")
    V["alt"] = altyazilar(soz, a, bas, son, V.get("rakam", []))
    return V


def efektler(V, d: Path) -> Path | None:
    """Kendi ürettiğimiz yumuşak efektler (lisans derdi yok): sahne geçişinde whoosh, öğe girişinde pop,
    damgada tok vuruş, sayaçta tık. Aynı anda üst üste binmesin diye aralık bırakılır."""
    olay, son_t = [], -9.0
    for s in V["sahneler"]:
        olay.append((s["t0"], "whoosh")); son_t = s["t0"]
        for o in sorted(s["ogeler"], key=lambda o: o["T"]):
            # Az ve kısık (kullanıcı 21.12): yalnız sahne geçişi + damga/çarpı vuruşu; yazı ve ikonlarda ses yok
            k = {"damga": "tok", "carpi": "tok"}.get(o["tip"])
            if k and o["T"] - son_t >= 0.45:
                olay.append((o["T"], k)); son_t = o["T"]
    if not olay:
        return None
    tmp = d / "_sfx"; tmp.mkdir(exist_ok=True)
    tur = {"whoosh": "anoisesrc=d=0.5:c=brown:a=0.9,lowpass=f=1400,highpass=f=120,afade=t=in:d=0.3:curve=qsin,"
                     "afade=t=out:st=0.3:d=0.2:curve=qsin,volume=1.3",
           "pop": "aevalsrc='0.7*sin(2*PI*(300+700*exp(-t*40))*t)*exp(-t*30)':d=0.15:s=44100",
           "tok": "aevalsrc='0.9*sin(2*PI*(120+180*exp(-t*30))*t)*exp(-t*18)':d=0.25:s=44100",
           "tik": "aevalsrc='0.5*sin(2*PI*1800*t)*exp(-t*90)':d=0.06:s=44100"}
    for k, f in tur.items():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f, "-ar", "44100", "-ac", "1", str(tmp / f"{k}.wav")], check=True)
    args, zin = [], []
    for j, (t0, k) in enumerate(olay):
        args += ["-i", str(tmp / f"{k}.wav")]; ms = max(0, int(t0 * 1000)); zin.append(f"[{j}]adelay={ms}|{ms}[s{j}]")
    cik = d / "_efekt.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", ";".join(zin) + ";" + "".join(f"[s{j}]" for j in range(len(olay)))
                    + f"amix=inputs={len(olay)}:normalize=0,apad,atrim=0:{V['sure']:.3f},volume={SFX_VOL}", "-ar", "48000", "-ac", "1", str(cik)], check=True)
    return cik


def parca(x):
    d, k, n0, n1 = x; V = hazirla(d); yol = d / f"_p{k}.mp4"; cv2.setNumThreads(1)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(yol)], stdin=subprocess.PIPE)
    for n in range(n0, n1):
        p.stdin.write(kare(V, n / FPS, d).tobytes())
    p.stdin.close(); p.wait()
    return yol


def izgara(d: Path) -> Path:
    V = hazirla(d)
    T = [s["t0"] + (s["t1"] - s["t0"]) * f for s in V["sahneler"] for f in (.45, .93)]
    kk = [kare(V, t, d).resize((270, 480), Image.LANCZOS) for t in T]
    n = 6; g = Image.new("RGB", (n * 276, -(-len(kk) // n) * 486), "black")
    for i, k in enumerate(kk):
        g.paste(k, (i % n * 276, i // n * 486))
    g.save(d / "izgara.jpg", quality=88)
    print(d / "izgara.jpg", f"{V['sure']:.1f} sn, {len(V['sahneler'])} sahne")
    return d / "izgara.jpg"


def render(d: Path) -> Path:
    V = hazirla(d); N = int(V["sure"] * FPS); adim = 150
    with ProcessPoolExecutor(max(1, os.cpu_count() or 2)) as h:
        Y = list(h.map(parca, [(d, k, a, min(N, a + adim)) for k, a in enumerate(range(0, N, adim))]))
    (d / "_liste.txt").write_text("\n".join(f"file '{y.as_posix()}'" for y in Y), encoding="utf-8")
    cik = d / "video.mp4"; ef = efektler(V, d)
    ses = ["-i", str(d / "ses.wav")] if (d / "ses.wav").exists() else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]
    ek = ["-i", str(ef)] if ef else []
    karis = ("[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,apad[v];" + ("[v][2:a]amix=inputs=2:normalize=0:duration=first[a]" if ef else "[v]anull[a]"))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(d / "_liste.txt"), *ses, *ek,
                    "-filter_complex", karis, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                    "-t", f"{N / FPS:.3f}", "-movflags", "+faststart", str(cik)], check=True)
    for y in Y:
        y.unlink()
    (d / "_liste.txt").unlink()
    print(cik, f"{N / FPS:.1f} sn")
    return cik


if __name__ == "__main__":
    klasor = Path(sys.argv[1]).resolve()
    izgara(klasor) if "--izgara" in sys.argv else render(klasor)
