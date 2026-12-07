#!/bin/bash
# Scarica, filtra e trasforma in database una zona di tools/zones.txt.
# Uso: tools/build_zone.sh nome_zona
set -euo pipefail
ZONE="$1"
LINE=$(grep -E "^${ZONE} \|" tools/zones.txt) || { echo "Zona sconosciuta: $ZONE"; exit 1; }
PARTS=${LINE#*|}
mkdir -p work out
FILTERED=()
for p in $PARTS; do
  name=$(basename "$p")
  echo "== $name"
  # Riprova anche se il collegamento viene rifiutato (Geofabrik a volte limita le connessioni)
  if ! curl -fsSL --retry 6 --retry-all-errors --retry-delay 30 --connect-timeout 30 \
       -o "work/$name.pbf" "https://download.geofabrik.de/${p}-latest.osm.pbf"; then
    echo "!! $name non scaricabile, salto"; continue
  fi
  osmium tags-filter --overwrite -e tools/filter.txt -o "work/$name.f.pbf" "work/$name.pbf"
  rm -f "work/$name.pbf"   # libera spazio subito
  FILTERED+=("work/$name.f.pbf")
done
[ ${#FILTERED[@]} -gt 0 ] || { echo "Nessun file per $ZONE"; exit 1; }
# Arricchimento (se le fonti sono state preparate dal job "sources")
EXTRA=(--parts "$PARTS")
[ -s sources/nsi_index.json.gz ] && EXTRA+=(--nsi sources/nsi_index.json.gz) || echo "(NSI non disponibile)"
[ -s sources/atp.jsonl.gz ] && EXTRA+=(--atp sources/atp.jsonl.gz) || echo "(AllThePlaces non disponibile)"
python3 tools/build_db.py "$ZONE" "out/$ZONE.db" "${FILTERED[@]}" "${EXTRA[@]}"
rm -f work/*.f.pbf
gzip -6 -f "out/$ZONE.db"
ls -la out/
