"""Depremler: AFAD resmi verisi; AFAD cevap vermezse EMSC (Avrupa-Akdeniz Sismoloji Merkezi) yedeği.

21.12.2026: Van 5,4 kaçtı; AFAD GitHub sunucusuna cevap vermiyor olabilir, bu yüzden EMSC yedeği eklendi."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import requests

from .core import SOURCES, db


def fetch_quakes(hours: int = 24) -> list:
    cfg = SOURCES["quake"]
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    params = {"start": start.strftime("%Y-%m-%dT%H:%M:%S"), "end": end.strftime("%Y-%m-%dT%H:%M:%S"),
              "minmag": cfg["min_magnitude_list"], "orderby": "timedesc", "format": "json"}
    r = requests.get(cfg["afad_url"], params=params, timeout=15)
    r.raise_for_status()
    con, out = db(), []
    for q in r.json():
        ts = datetime.fromisoformat(q["date"].replace("Z", "")).replace(tzinfo=timezone.utc).timestamp()
        place = q.get("location") or f'{q.get("province", "")} {q.get("district", "")}'.strip()
        row = (str(q["eventID"]), float(q["magnitude"]), place, float(q.get("depth", 0)), ts,
               q.get("country") or "Türkiye")
        con.execute("INSERT OR IGNORE INTO quakes(id,mag,place,depth,ts,country) VALUES(?,?,?,?,?,?)", row)
        out.append(row)
    con.commit()
    return out


EMSC = "https://www.seismicportal.eu/fdsnws/event/1/query"
TR_BOX = dict(minlat=34.5, maxlat=43.5, minlon=24.5, maxlon=46.0)   # Türkiye ve yakın çevresi


def _place(lat: float, lon: float, region: str) -> tuple[str, str]:
    """Koordinattan 'İlçe (İl)' ve ülke (OpenStreetMap Nominatim, yalnız büyük depremde tek istek)."""
    try:
        a = requests.get("https://nominatim.openstreetmap.org/reverse", timeout=10,
                         headers={"User-Agent": "HaberBot/1.0 (deprem karti)", "Accept-Language": "tr"},
                         params={"lat": lat, "lon": lon, "format": "json", "zoom": 10}).json().get("address", {})
        ilce = a.get("town") or a.get("county") or a.get("city_district") or a.get("village") or ""
        il = (a.get("province") or a.get("state") or a.get("city") or "").removesuffix(" İli")
        place = f"{ilce} ({il})" if ilce and il and ilce != il else (il or ilce)
        if place:
            return place, a.get("country", "Türkiye")
    except Exception:  # noqa: BLE001
        pass
    return region.title(), ("Türkiye" if "TURKEY" in region.upper() else region.title())


def fetch_emsc(hours: int = 1) -> list:
    """AFAD'a ulaşılamazsa: EMSC'den Türkiye çevresindeki depremler. Aynı deprem AFAD'dan da
    gelmişse (±3 dk, büyüklük farkı <0,6) yeniden eklenmez: çift paylaşım olmaz."""
    cfg = SOURCES["quake"]
    start = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    r = requests.get(EMSC, timeout=15, params={"format": "json", "starttime": start,
                                               "minmag": cfg["min_magnitude_list"], **TR_BOX})
    r.raise_for_status()
    con, out = db(), []
    for f in r.json().get("features", []):
        p = f["properties"]
        ts = datetime.fromisoformat(p["time"].replace("Z", "")).replace(tzinfo=timezone.utc).timestamp()
        mag = float(p["mag"])
        if con.execute("SELECT 1 FROM quakes WHERE ABS(ts-?)<180 AND ABS(mag-?)<0.6", (ts, mag)).fetchone():
            continue
        place, country = _place(p["lat"], p["lon"], p.get("flynn_region", ""))
        row = ("emsc" + str(p.get("source_id") or f["id"]), mag, place, abs(float(p.get("depth") or 0)), ts, country)
        con.execute("INSERT OR IGNORE INTO quakes(id,mag,place,depth,ts,country) VALUES(?,?,?,?,?,?)", row)
        out.append(row)
    con.commit()
    return out


def pending_big_quakes(max_age: int = 3 * 3600) -> list:
    """Paylaşılacak depremler: Türkiye'de >= 5.0, komşu ülkelerde >= 6.0 (son 3 saat)."""
    cfg = SOURCES["quake"]
    con = db()
    for r in con.execute("SELECT * FROM quakes WHERE status='new' AND mag>=? AND ts<?",
                         (cfg["min_magnitude_post"], time.time() - max_age)).fetchall():
        print(f"  ! büyük deprem geç görüldü, anlık paylaşılmadı: {r['mag']} {r['place']}", flush=True)
        con.execute("UPDATE quakes SET status='late' WHERE id=?", (r["id"],))
    con.commit()
    rows = con.execute("SELECT * FROM quakes WHERE status='new' AND mag>=? AND ts>=? ORDER BY ts",
                       (cfg["min_magnitude_post"], time.time() - max_age)).fetchall()
    return [r for r in rows if r["country"] in ("Türkiye", None) or r["mag"] >= cfg["min_magnitude_foreign"]]
