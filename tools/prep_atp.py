#!/usr/bin/env python3
"""
AllThePlaces (zip di GeoJSON) -> file compatto per BestWays.
Uso: prep_atp.py output.zip atp.jsonl.gz

Una riga JSON per negozio: [lat, lon, wikidata, marchio, nome, orari, sito, telefono, chiave, valore]
Tiene solo i punti con coordinate e con orari o marchio Wikidata.
"""
import gzip
import json
import sys
import zipfile

CAT_KEYS = ("amenity", "shop", "tourism", "leisure", "healthcare", "office", "craft")


def main():
    src, out = sys.argv[1], sys.argv[2]
    kept = 0
    files = 0
    with zipfile.ZipFile(src) as z, gzip.open(out, "wt", encoding="utf-8") as f:
        for info in z.infolist():
            if not info.filename.endswith(".geojson") or info.file_size == 0:
                continue
            files += 1
            try:
                data = json.loads(z.read(info).decode("utf-8"))
            except Exception:
                continue
            for feat in data.get("features", []):
                geom = feat.get("geometry") or {}
                if geom.get("type") != "Point":
                    continue
                try:
                    lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
                except Exception:
                    continue
                if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
                    continue
                p = feat.get("properties") or {}
                q = (p.get("brand:wikidata") or "").split(";")[0].strip()
                oh = p.get("opening_hours") or ""
                if not q and not oh:
                    continue
                k = v = ""
                for ck in CAT_KEYS:
                    if p.get(ck):
                        k, v = ck, str(p[ck])
                        break
                row = [round(lat, 6), round(lon, 6), q, p.get("brand") or "", p.get("name") or "",
                       oh, p.get("website") or "", p.get("phone") or "", k, v]
                f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                kept += 1
    print(f"AllThePlaces: {files} file, {kept} punti utili -> {out}")


if __name__ == "__main__":
    main()
