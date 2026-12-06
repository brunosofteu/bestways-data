#!/usr/bin/env python3
"""
BestWays - crea il database dei luoghi da uno o più file OpenStreetMap (.osm.pbf già filtrati).

Uso: build_db.py nome_zona uscita.db file1.pbf [file2.pbf ...]

Database SQLite:
  poi      : un luogo per riga (colonne principali per filtrare + tutti i tag utili in JSON)
  poi_rt   : indice geografico R*Tree
  meta     : nome zona, data, numero luoghi, celle coperte (0,5 gradi) per sapere se una posizione è coperta
"""
import json
import math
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
}

AMENITY = set("""restaurant fast_food cafe bar pub biergarten ice_cream pharmacy hospital clinic doctors dentist
veterinary fuel charging_station parking motorcycle_parking car_wash atm bank post_office police townhall toilets
drinking_water recycling cinema theatre nightclub spa public_bath taxi bus_station""".split())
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


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(1)
    zone, out, inputs = sys.argv[1], sys.argv[2], sys.argv[3:]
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
    meta = {
        "zone": zone,
        "built": time.strftime("%Y-%m-%d"),
        "count": str(col.count),
        "cells": json.dumps(sorted(f"{a},{b}" for a, b in col.cells)),
    }
    db.executemany("INSERT INTO meta VALUES(?,?)", meta.items())
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"{zone}: {col.count} luoghi, {len(col.cells)} celle -> {out}")


if __name__ == "__main__":
    main()
