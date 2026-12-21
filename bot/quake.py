"""Depremler: yalnızca AFAD resmi verisi."""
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


def pending_big_quakes(max_age: int = 3 * 3600) -> list:
    """Paylaşılacak depremler: Türkiye'de >= 5.0, komşu ülkelerde >= 6.0 (son 3 saat)."""
    cfg = SOURCES["quake"]
    rows = db().execute("SELECT * FROM quakes WHERE status='new' AND mag>=? AND ts>=? ORDER BY ts",
                        (cfg["min_magnitude_post"], time.time() - max_age)).fetchall()
    return [r for r in rows if r["country"] in ("Türkiye", None) or r["mag"] >= cfg["min_magnitude_foreign"]]
