"""Ortak yardımcılar: ayarlar, veritabanı, Türkçe metin işlemleri."""
from __future__ import annotations

import hashlib
import html
import re
import sqlite3
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"
FONTS = ROOT / "assets" / "fonts"


def load_yaml(name: str) -> dict:
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


SETTINGS = load_yaml("settings.yaml")
SOURCES = load_yaml("sources.yaml")

# ---------- Türkçe metin ----------
_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")
STOP = set("""ve ile de da bir bu şu o için gibi daha en çok mi mı mu mü ki ya
ne olarak olan oldu son dakika flaş açıklama açıkladı dedi haber video foto
galeri canlı izle güncel""".split())


def tr_lower(s: str) -> str:
    return s.translate(_TR_LOWER).lower()


def clean_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def normalize_title(s: str) -> str:
    """Eşleştirme için: küçük harf, aksansız, noktalama ve dolgu kelimeleri atılmış."""
    s = tr_lower(clean_html(s))
    s = re.sub(r"^(son dakika|flaş|sıcak gelişme)\s*[:|!-]*\s*", "", s)
    s = s.translate(_ASCII)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    words = [w for w in s.split() if w not in {x.translate(_ASCII) for x in STOP} and len(w) > 1]
    return " ".join(words)


def uid(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


# ---------- Veritabanı ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(
  id TEXT PRIMARY KEY, publisher TEXT, tier INT, title TEXT, norm TEXT,
  summary TEXT, link TEXT, published REAL, fetched REAL, story TEXT);
CREATE INDEX IF NOT EXISTS ix_art_pub ON articles(published);
CREATE TABLE IF NOT EXISTS stories(
  id TEXT PRIMARY KEY, title TEXT, category TEXT, score REAL,
  publishers INT, first_seen REAL, last_seen REAL, verified INT DEFAULT 0,
  status TEXT DEFAULT 'new');      -- new | queued | posted | skipped
CREATE TABLE IF NOT EXISTS quakes(
  id TEXT PRIMARY KEY, mag REAL, place TEXT, depth REAL, ts REAL, status TEXT DEFAULT 'new',
  country TEXT);
CREATE TABLE IF NOT EXISTS queue(
  ref TEXT PRIMARY KEY, kind TEXT, caption TEXT, files TEXT, ts REAL, chars INT DEFAULT 0,
  status TEXT DEFAULT 'new');      -- new | waiting | approved | posted | rejected | failed
CREATE TABLE IF NOT EXISTS ai_calls(ts REAL);   -- anlık haber için yapılan Gemini çağrıları
CREATE TABLE IF NOT EXISTS written(story TEXT PRIMARY KEY, worth INT, data TEXT);   -- Gemini'nin yazdığı, sırada bekleyen
CREATE TABLE IF NOT EXISTS daily_tried(day TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS pixabay(q TEXT PRIMARY KEY, ts REAL, urls TEXT);  -- Pixabay şartı: arama 24 saat önbellekte
CREATE TABLE IF NOT EXISTS posts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref TEXT, ts REAL, media_id TEXT, chars INT DEFAULT 0);
"""


def db() -> sqlite3.Connection:
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DATA / "news.db")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
