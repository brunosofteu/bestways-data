# bestways-data

Crea ogni mese i database dei luoghi per il server BestWays (Raspberry):
Italia, USA (4 zone) ed Europa (10 zone), dai dati OpenStreetMap di Geofabrik.

- Avvio manuale: **Actions → Database luoghi BestWays → Run workflow**
- Risultato: una **Release** con un file `.db.gz` per ogni zona di `tools/zones.txt`
- Il Raspberry scarica da solo l'ultima release (script `update_data.sh`).

## Arricchimento
Prima delle zone, il job `sources` prepara due fonti gratuite:
- **Name Suggestion Index** (BSD-3): riconosce i marchi e aggiunge `brand:wikidata` → logo nella app.
- **AllThePlaces** (CC0): orari, sito e telefono dai siti ufficiali delle catene; aggiunge
  anche i negozi di catena che mancano in OpenStreetMap (`source=AllThePlaces`).
Se una fonte non è disponibile i database si creano comunque, solo con OpenStreetMap.

Il repository deve essere **pubblico**, così il Raspberry scarica senza password.
Dati © OpenStreetMap contributors, licenza ODbL.
