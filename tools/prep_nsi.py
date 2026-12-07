#!/usr/bin/env python3
"""
Name Suggestion Index -> indice compatto per BestWays.
Uso: prep_nsi.py nsi.json nsi_index.json.gz

Per ogni nome normalizzato: elenco di [chiave, valore, wikidata, marchio, include, exclude]
(solo i marchi "brands/*" con brand:wikidata).
"""
import gzip
import json
import sys

from norm import norm


def main():
    src, out = sys.argv[1], sys.argv[2]
    nsi = json.load(open(src, encoding="utf-8"))["nsi"]
    index = {}
    n = 0
    for tree, block in nsi.items():
        parts = tree.split("/")
        if len(parts) != 3 or parts[0] != "brands":
            continue
        for it in block.get("items", []):
            tags = it.get("tags", {})
            q = tags.get("brand:wikidata")
            if not q:
                continue
            brand = tags.get("brand") or tags.get("name") or it.get("displayName", "")
            cats = [[parts[1], parts[2]]]
            for mt in it.get("matchTags", []):
                kv = mt.split("/")
                if len(kv) == 2:
                    cats.append(kv)
            ls = it.get("locationSet", {})
            inc = [str(x).lower() for x in ls.get("include", []) if isinstance(x, str)]
            exc = [str(x).lower() for x in ls.get("exclude", []) if isinstance(x, str)]
            names = {tags.get("name"), tags.get("brand"), it.get("displayName", "").split(" (")[0]}
            names |= set(it.get("matchNames", []))
            for nm in names:
                key = norm(nm)
                if len(key) < 2:
                    continue
                for k, v in cats:
                    index.setdefault(key, []).append([k, v, q, brand, inc, exc])
                    n += 1
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    print(f"NSI: {len(index)} nomi, {n} voci -> {out}")


if __name__ == "__main__":
    main()
