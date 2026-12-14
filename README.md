# copilote_agent
Une appli web qui aide Bruno, menuisier, à faire ses devis plus vite et à retrouver ses règles de TVA et ses accords fournisseurs. Projet de groupe, hackathon HETIC de décembre 2026.

## Pipeline données (axe Données & SQL)

Nettoie les fichiers bruts de `data/raw/` (jamais modifiés) et produit une base conforme
au contrat du groupe (section 2).

```bash
pip install -r requirements.txt
python -m src.ingest.run_all     # depuis la racine du dépôt
python -m pytest                 # tests
```

Sorties dans `data/clean/` :

- `ateliers_michel.db` : base SQLite locale, non commitée (schéma : `db/schema.sql`, en syntaxe
  PostgreSQL ; pour SQLite, le pipeline remplace seulement `SERIAL PRIMARY KEY` par `INTEGER PRIMARY KEY`) ;
- un CSV par table (UTF-8, séparateur `,`, décimales `.`, dates ISO) ;
- `rapport_qualite.md` : règles appliquées, doublons, anomalies à vérifier.

Chaque valeur nettoyée garde sa valeur brute dans `<colonne>_source`. La table `anomalies`
trace les valeurs non nettoyées (`a_verifier`), corrigées par hypothèse (`corrigee`) et les
lignes écartées (`ignoree`).

Chaque source peut aussi être lancée seule pour contrôle :
`python -m src.ingest.devis` (ou `poses`, `compta`, `referentiel`).
