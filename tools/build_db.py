#!/usr/bin/env python3
"""
BestWays - crea il database dei luoghi da uno o più file OpenStreetMap (.osm.pbf già filtrati).

Uso: build_db.py nome_zona uscita.db file1.pbf [file2.pbf ...]
          [--parts "europe/italy/nord-ovest ..."] [--nsi nsi_index.json.gz] [--atp atp.jsonl.gz]

Con --nsi:  aggiunge marchio e brand:wikidata (=> logo) ai luoghi con il nome di una catena.
Con --atp:  completa orari, sito e telefono dai siti ufficiali delle catene (AllThePlaces)
            e aggiunge i negozi di catena che mancano in OpenStreetMap.

Database SQLite:
  poi      : un luogo per riga (colonne principali per filtrare + tutti i tag utili in JSON)
  poi_rt   : indice geografico R*Tree
  meta     : nome zona, data, numero luoghi, celle coperte (0,5 gradi) per sapere se una posizione è coperta
"""
import gzip
import json
import math
import os
import sqlite3
import sys
import time

import osmium

# Colonne usate dal server per filtrare in fretta
COLS = ["amenity", "shop", "tourism", "leisure", "railway", "highway", "public_transport",
        "emergency", "sport", "cuisine", "beauty", "station", "subway", "access"]

KEEP_PREFIX = ("addr:",)
KEEP = set(COLS) | {
    "name", "brand", "brand:wikidata", "wikidata", "operator", "operator:wikidata",
    "opening_hours", "phone", "contact:phone", "contact:mobile", "website", "contact:website", "url",
    "wheelchair", "takeaway", "outdoor_seating", "craft", "office", "healthcare",
    "name:it", "name:en", "name:es", "name:fr", "name:de", "name:zh",
    "source", "source:opening_hours", "vending",
}

AMENITY = set("""restaurant fast_food cafe bar pub biergarten ice_cream pharmacy hospital clinic doctors dentist
veterinary fuel charging_station parking motorcycle_parking car_wash atm bank post_office police townhall toilets
drinking_water recycling cinema theatre nightclub spa public_bath taxi bus_station parcel_locker""".split())
TOURISM = set("hotel motel guest_house apartment chalet hostel camp_site caravan_site museum gallery theme_park".split())
LEISURE = set("""park playground fitness_centre sports_centre swimming_pool water_park sauna spa amusement_arcade
bowling_alley ice_rink track""".split())


def relevant(t):
    """Stessa logica del filtro osmium (i nodi delle vie arrivano senza tag e vanno scartati)."""
    if "shop" in t:
        return True
    if t.get("amenity") in AMENITY:
        return True
    if t.get("tourism") in TOURISM:
        return True
    if t.get("leisure") in LEISURE:
        return True
    if t.get("railway") in ("station", "halt", "tram_stop"):
        return True
    if t.get("public_transport") == "station":
        return True
    if t.get("highway") == "bus_stop":
        return True
    if t.get("emergency") == "defibrillator":
        return True
    if "parcel" in t.get("vending", ""):          # vecchio modo di mappare i locker
        return True
    return False


def slim(t):
    return {k: v for k, v in t.items() if k in KEEP or k.startswith(KEEP_PREFIX)}


class Collector(osmium.SimpleHandler):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.batch = []
        self.count = 0
        self.cells = set()

    def add(self, kind, oid, lat, lon, tags):
        t = slim(tags)
        row = [kind[0] + str(oid), lat, lon] + [t.get(c) for c in COLS] + [
            t.get("name", "").lower() or None,
            t.get("brand", "").lower() or None,
            t.get("operator", "").lower() or None,
            json.dumps(t, ensure_ascii=False, separators=(",", ":")),
        ]
        self.batch.append(row)
        self.cells.add((math.floor(lat * 2), math.floor(lon * 2)))
        if len(self.batch) >= 20000:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        cur = self.db.cursor()
        for row in self.batch:
            cur.execute("INSERT INTO poi(osm,lat,lon," + ",".join(COLS) + ",name_l,brand_l,operator_l,tags) "
                        "VALUES(" + ",".join("?" * (len(COLS) + 7)) + ")", row)
            pid = cur.lastrowid
            cur.execute("INSERT INTO poi_rt VALUES(?,?,?,?,?)", (pid, row[1], row[1], row[2], row[2]))
        self.db.commit()
        self.count += len(self.batch)
        self.batch = []

    def node(self, n):
        if not n.tags:
            return
        t = {tag.k: tag.v for tag in n.tags}
        if relevant(t) and n.location.valid():
            self.add("node", n.id, n.location.lat, n.location.lon, t)

    def way(self, w):
        t = {tag.k: tag.v for tag in w.tags}
        if not relevant(t):
            return
        if t.get("leisure") == "park" and "name" not in t:
            return  # aiuole e verde senza nome: non servono
        lat = lon = 0.0
        n = 0
        for nd in w.nodes:
            if nd.location.valid():
                lat += nd.location.lat
                lon += nd.location.lon
                n += 1
        if n:
            self.add("way", w.id, lat / n, lon / n, t)



# ---------------------------------------------------------------------------
# Arricchimento: Name Suggestion Index (marchi/loghi) e AllThePlaces (orari)
# ---------------------------------------------------------------------------
GRID = 0.01  # celle di circa 1 km per cercare i vicini


def _dist(lat1, lon1, lat2, lon2):
    dx = (lon2 - lon1) * 111320.0 * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat2 - lat1) * 111320.0
    return math.hypot(dx, dy)


def _loc_ok(inc, exc, countries, regions):
    """L'insieme di luoghi del marchio (NSI locationSet) comprende questa zona?"""
    ok = False
    for code in inc:
        c = code.split(".")[0].split("-")[0]  # 'gb-eng' -> 'gb', 'us-ny.geojson' -> 'us'
        if code in regions or c in countries:
            ok = True
            break
    if not ok:
        return False
    # esclusioni: valgono solo se la zona è un paese unico
    if len(countries) == 1:
        for code in exc:
            if code.split(".")[0].split("-")[0] in countries and "-" not in code:
                return False
    return True


def enrich(db, col, opts):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from norm import norm, zone_codes
    countries, regions = zone_codes(opts["parts"].split())
    stats = {"nsi_brand": 0, "atp_hours": 0, "atp_web": 0, "atp_new": 0}

    rows = db.execute("SELECT id, lat, lon, tags FROM poi").fetchall()
    tags_by_id = {r[0]: json.loads(r[3]) for r in rows}
    pos = {r[0]: (r[1], r[2]) for r in rows}
    changed = set()

    # --- 1. Name Suggestion Index: marchio dal nome ---
    if opts["nsi"] and os.path.exists(opts["nsi"]):
        with gzip.open(opts["nsi"], "rt", encoding="utf-8") as f:
            nsi = json.load(f)
        for pid, t in tags_by_id.items():
            if t.get("brand:wikidata"):
                continue
            cands = nsi.get(norm(t.get("brand") or t.get("name") or ""))
            if not cands:
                continue
            found = {}
            for k, v, q, brand, inc, exc in cands:
                if t.get(k) == v and _loc_ok(inc, exc, countries, regions):
                    found[q] = brand
            if len(found) == 1:  # un solo marchio possibile: nessun dubbio
                q, brand = next(iter(found.items()))
                t["brand:wikidata"] = q
                t.setdefault("brand", brand)
                changed.add(pid)
                stats["nsi_brand"] += 1

    # --- 2. AllThePlaces: orari, sito, telefono + negozi mancanti ---
    if opts["atp"] and os.path.exists(opts["atp"]):
        # indice dei luoghi OSM per marchio e per cella
        by_brand = {}
        by_cat = {}
        for pid, t in tags_by_id.items():
            lat, lon = pos[pid]
            cell = (int(lat // GRID), int(lon // GRID))
            q = t.get("brand:wikidata")
            if q:
                by_brand.setdefault((q, cell), []).append(pid)
            for k in ("shop", "amenity", "tourism", "leisure"):
                if t.get(k):
                    by_cat.setdefault((k, t[k], cell), []).append(pid)

        def near(index, key3, lat, lon, maxd):
            best, bd = None, maxd
            c0, c1 = int(lat // GRID), int(lon // GRID)
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for pid in index.get(key3 + ((c0 + i, c1 + j),), ()):
                        d = _dist(lat, lon, *pos[pid])
                        if d < bd:
                            best, bd = pid, d
            return best

        new_rows = []
        with gzip.open(opts["atp"], "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    lat, lon, q, brand, name, oh, web, phone, k, v = json.loads(line)
                except Exception:
                    continue
                if (math.floor(lat * 2), math.floor(lon * 2)) not in col.cells:
                    continue  # fuori dalla zona
                pid = near(by_brand, (q,), lat, lon, 150) if q else None
                if pid is None and k and v:
                    pid = near(by_cat, (k, v), lat, lon, 60)
                    if pid is not None and q and tags_by_id[pid].get("brand:wikidata") not in (None, q):
                        pid = None  # stessa categoria ma marchio diverso: non è lui
                if pid is not None:
                    t = tags_by_id[pid]
                    if oh and not t.get("opening_hours"):
                        t["opening_hours"] = oh
                        t["source:opening_hours"] = "AllThePlaces"
                        stats["atp_hours"] += 1
                        changed.add(pid)
                    if web and not (t.get("website") or t.get("contact:website")):
                        t["website"] = web
                        stats["atp_web"] += 1
                        changed.add(pid)
                    if phone and not (t.get("phone") or t.get("contact:phone")):
                        t["phone"] = phone
                        changed.add(pid)
                    if q and not t.get("brand:wikidata"):
                        t["brand:wikidata"] = q
                        if brand:
                            t.setdefault("brand", brand)
                        changed.add(pid)
                    continue
                # Negozio di catena non presente in OpenStreetMap: lo aggiungo
                if not (k and v and q):
                    continue
                nt = {k: v, "brand": brand, "brand:wikidata": q, "name": name or brand,
                      "source": "AllThePlaces"}
                if oh:
                    nt["opening_hours"] = oh
                if web:
                    nt["website"] = web
                if phone:
                    nt["phone"] = phone
                if relevant(nt):
                    new_rows.append((lat, lon, nt))
                    # evita doppioni tra punti AllThePlaces vicini dello stesso marchio
                    fake = -(len(new_rows))
                    pos[fake] = (lat, lon)
                    by_brand.setdefault((q, (int(lat // GRID), int(lon // GRID))), []).append(fake)
                    tags_by_id[fake] = nt

        for i, (lat, lon, nt) in enumerate(new_rows, 1):
            col.add("atp", i, lat, lon, nt)   # identificativo "a1", "a2", ...
            stats["atp_new"] += 1

    # scrive le modifiche ai luoghi esistenti
    cur = db.cursor()
    for pid in changed:
        if pid < 0:
            continue
        t = tags_by_id[pid]
        cur.execute("UPDATE poi SET tags = ?, brand_l = ? WHERE id = ?",
                    (json.dumps(t, ensure_ascii=False, separators=(",", ":")),
                     (t.get("brand") or "").lower() or None, pid))
    db.commit()
    return stats


def parse_args(argv):
    opts = {"--parts": "", "--nsi": "", "--atp": ""}
    rest = []
    i = 0
    while i < len(argv):
        if argv[i] in opts and i + 1 < len(argv):
            opts[argv[i]] = argv[i + 1]
            i += 2
        else:
            rest.append(argv[i])
            i += 1
    return {k.lstrip("-"): v for k, v in opts.items()}, rest


def main():
    opts, args = parse_args(sys.argv[1:])
    if len(args) < 3:
        print(__doc__)
        sys.exit(1)
    zone, out, inputs = args[0], args[1], args[2:]
    db = sqlite3.connect(out)
    db.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        DROP TABLE IF EXISTS poi; DROP TABLE IF EXISTS poi_rt; DROP TABLE IF EXISTS meta;
        CREATE TABLE poi(id INTEGER PRIMARY KEY, osm TEXT, lat REAL, lon REAL, """
                     + ", ".join(c + " TEXT" for c in COLS) + """,
            name_l TEXT, brand_l TEXT, operator_l TEXT, tags TEXT);
        CREATE VIRTUAL TABLE poi_rt USING rtree(id, minlat, maxlat, minlon, maxlon);
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    col = Collector(db)
    for f in inputs:
        t0 = time.time()
        before = col.count + len(col.batch)
        col.apply_file(f, locations=True, idx="flex_mem")
        col.flush()
        print(f"{f}: {col.count - before} luoghi in {time.time() - t0:.0f}s", flush=True)
    col.flush()
    stats = {}
    if opts["nsi"] or opts["atp"]:
        stats = enrich(db, col, opts)
    col.flush()
    meta = {
        "zone": zone,
        "built": time.strftime("%Y-%m-%d"),
        "count": str(col.count),
        "cells": json.dumps(sorted(f"{a},{b}" for a, b in col.cells)),
        "enrich": json.dumps(stats),
    }
    db.executemany("INSERT INTO meta VALUES(?,?)", meta.items())
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"{zone}: {col.count} luoghi, {len(col.cells)} celle -> {out}  {stats}")


if __name__ == "__main__":
    main()
