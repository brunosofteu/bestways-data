# bestways-data

Crea ogni mese i database dei luoghi per il server BestWays (Raspberry):
Italia e USA (divisi in 4 zone), dai dati OpenStreetMap di Geofabrik.

- Avvio manuale: **Actions → Database luoghi BestWays → Run workflow**
- Risultato: una **Release** con `italy.db.gz`, `usa-northeast.db.gz`, `usa-midwest.db.gz`,
  `usa-south.db.gz`, `usa-west.db.gz`
- Il Raspberry scarica da solo l'ultima release (script `update_data.sh`).

Il repository deve essere **pubblico**, così il Raspberry scarica senza password.
Dati © OpenStreetMap contributors, licenza ODbL.
