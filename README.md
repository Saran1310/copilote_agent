# copilote_agent
Une appli web qui aide Bruno, menuisier, à faire ses devis plus vite et à retrouver ses règles de TVA et ses accords fournisseurs. Projet de groupe, hackathon HETIC de décembre 2026.

## Pipeline données (axe Données & SQL)

Nettoie les fichiers bruts de `data/raw/` (jamais modifiés) et produit une base SQLite.

```bash
pip install -r requirements.txt
python -m src.ingest.run_all     # depuis la racine du dépôt
python -m pytest                 # tests
```

Sorties dans `data/clean/` :

- `ateliers_michel.db` : base SQLite (schéma : `db/schema.sql`, compatible PostgreSQL) ;
- un CSV par table (UTF-8, séparateur `,`, décimales `.`, dates ISO) ;
- `rapport_qualite.md` : corrections, doublons et cas à trancher à la main.

Pour les devis, utiliser la vue `v_devis`, qui exclut les doublons. Chaque valeur
normalisée a sa valeur brute à côté (colonnes `*_source`) ; la table `anomalies`
trace chaque correction.

**Rattacher les fournisseurs** : remplir la colonne `fournisseur` de
`data/manual/fournisseur_alias.csv` (séparateur `;`) avec le nom exact d'un fournisseur
du référentiel, puis relancer le pipeline. Ce fichier est créé au premier lancement ;
les lignes déjà remplies ne sont jamais écrasées.

Chaque source peut aussi être lancée seule pour contrôle :
`python -m src.ingest.devis` (ou `poses`, `compta`, `referentiel`).
