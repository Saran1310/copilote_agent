# copilote_agent
Une appli web qui aide Bruno, menuisier, à faire ses devis plus vite et à retrouver ses règles de TVA et ses accords fournisseurs. Projet de groupe, hackathon HETIC de décembre 2026.

## Pipeline données (axe Données & SQL)

Nettoie les fichiers bruts de `data/raw/` et les saisies manuelles de `data/manual/` (jamais modifiés) et produit une base conforme
au contrat du groupe (section 2).

```bash
pip install -r requirements.txt
python -m src.ingest.run_all     # depuis la racine du dépôt
python -m pytest                 # tests
```

Sorties dans `data/clean/` :

- `ateliers_michel.db` : base SQLite locale, non commitée. Le schéma `db/schema.sql` est en syntaxe
  PostgreSQL ; pour SQLite, le pipeline applique seulement les traductions listées dans
  `run_all.TRADUCTIONS_SQLITE` (`SERIAL`, arithmétique de dates des vues) ;
- un CSV par table (UTF-8, séparateur `,`, décimales `.`, dates ISO) ;
- `graphe/` : produits (22 : 14 du référentiel, 8 de Bruno), fournisseurs, règles et accords
  pour le graphe (contrat, section 3) ;
- `devis_pdf/lignes_extraites.csv` : toutes les lignes lues dans les vieux devis PDF ;
- `rapport_qualite.md` : règles appliquées, doublons, anomalies à vérifier.

Vues : `v_tableau_de_bord` (effectifs par statut, `taux_signature` = signés / (signés + refusés),
`ca_prevu_ht` = somme des `total_ht` des devis envoyés) et `v_devis_sans_reponse` (devis envoyés
sans réponse depuis 15 jours ou plus, au jour de la requête).

Chaque valeur nettoyée garde sa valeur brute dans `<colonne>_source`. La table `anomalies`
trace les valeurs non nettoyées (`a_verifier`), corrigées par hypothèse (`corrigee`) et les
lignes écartées (`ignoree`).

Factures fournisseurs : pas d'OCR. Les 6 factures scannées sont transcrites à la main dans
`data/manual/factures_saisies.csv` et `data/manual/lignes_facture_saisies.csv` (séparateur `;`,
point décimal), puis chargées dans `factures` et `lignes_facture` avec `confiance_ocr` = 1.0
(saisie vérifiée). Les réfs lues sur les factures (`FENPVC2V`, `PF PVC`…) sont ajoutées à
`produits_alias` (source `facture`).

Chaque source peut aussi être lancée seule pour contrôle :
`python -m src.ingest.devis` (ou `poses`, `compta`, `referentiel`, `devis_pdf`, `factures`).

### Résumé des anomalies

279 anomalies : 216 à vérifier, 57 corrigées par hypothèse, 6 lignes écartées.
Le détail est dans `data/clean/rapport_qualite.md`.

| Source | À vérifier | Principaux problèmes |
|---|---:|---|
| Suivi des devis | 90 | statut vide (22), TVA 5,5 % sans mention RGE (20), TVA absente ou « ? » (20), lignes « doublon ? » et doublons possibles (18), jour et mois peut-être inversés (6), relances contradictoires (4) |
| Export compta | 69 | avoirs fournisseurs passés au débit (28), sens bancaire inhabituel (14), débit et crédit sur la même écriture (10), écritures sans montant (9), virements sans client (8) |
| Planning des poses | 29 | heures réelles absentes (17), poseur sur deux chantiers le même jour (12) |
| Vieux devis PDF | 14 | aucun des 5 PDF ne correspond au suivi (numéro absent, au format `DV…`, ou attribué à un autre client) : rien n'est rattaché et `lignes_devis` reste vide ; nom de fichier différent du client (5), TVA réduite sans attestation (2), TTC faux d'un centime (1), pose sans montant (1) |
| Factures fournisseurs | 11 | les 6 factures sont absentes de l'export compta (6), « voir avoir » sur FA5369 et FA9615 (2), « payé chq 12/03 » sur 2026/5758, datée du 01/09 (1), nom de scan à l'accent abîmé au dézippage (`Nume╠ürisation`, 2 fichiers non renommés ; `fichier_source` garde le nom exact) ; les totaux recalculés tombent tous juste |
| Référentiel | 3 | règles de majoration qui portent un taux de TVA |

Corrigées par hypothèse (57) : année 2026 ajoutée aux dates (33), statut « ok » pris pour signé (9),
étage sans ascenseur déduit d'une remarque (9), prix « ~ » pris tels quels (3), relances lues dans
le statut (2), note retirée d'un nom de fournisseur (1).
Lignes écartées (6) : les 3 lignes marquées `DOUBLON` et 3 lignes vides du suivi.
