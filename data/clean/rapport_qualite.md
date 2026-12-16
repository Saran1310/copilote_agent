# Rapport qualité des données : Ateliers Michel

> Généré par `python -m src.ingest.run_all` : ne pas modifier à la main, il est réécrit à chaque exécution. Données fictives (exercice pédagogique HETIC). Modèle : contrat du groupe, section 2.

## 1. Synthèse

- **279** anomalies dans la table `anomalies` : **216** à vérifier, **57** corrigées par hypothèse, **6** lignes écartées.
- Les simples conversions de format ne sont pas des anomalies : elles sont comptées en section 3.

| Table | Lignes |
|---|---|
| anomalies | 279 |
| chantiers | 64 |
| clients | 12 |
| devis | 95 |
| ecritures_compta | 219 |
| factures | 6 |
| lignes_devis | 0 |
| lignes_facture | 19 |
| poses | 109 |
| produits_alias | 23 |

Anomalies par fichier et par action :

| Fichier | À vérifier à la main | Corrigées par hypothèse | Lignes écartées |
|---|---|---|---|
| 2-Referentiels-Ateliers-Michel.xlsx | 3 | 0 | 0 |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | 90 | 57 | 6 |
| devis_Pasquier_3.pdf | 4 | 0 | 0 |
| devis_Pasquier_5.pdf | 2 | 0 | 0 |
| devis_Saint-Sylvain_4.pdf | 3 | 0 | 0 |
| devis_Tilleuls_1.pdf | 2 | 0 | 0 |
| devis_Tilleuls_2.pdf | 3 | 0 | 0 |
| export_compta_2026_cabinet.csv | 69 | 0 | 0 |
| factures_saisies.csv | 9 | 0 | 0 |
| planning poses 2026.xlsx | 29 | 0 | 0 |
| scan_Nume╠ürisation_20260392.jpg | 1 | 0 | 0 |
| scan_Nume╠ürisation_20260695.jpg | 1 | 0 | 0 |

## 2. Règles de nettoyage

Règles du contrat (section 2), appliquées sans exception :

- **Numéros** : `D2`, `D26`, `2026/7` deviennent `D2026-002`, `D2026-026`, `D2026-007` (colonne `id`) ;
  le numéro d'origine reste dans `numero_origine`.
- **Statuts** : `signé`, `SIGNE`, `ok` → `signe` (`ok` est tracé, à confirmer) ; `envoyé`, `relancé 2x`,
  `en attente` → `envoye` ; `perdu` → `refuse` ; `à refaire` → `brouillon` ; vide → `inconnu`.
- **TVA** (en %) : `5,5 RGE`, `5,5`, `5.5%` → 5.5 ; `10`, `10%` → 10 ; `20` → 20 ; `?` et vide → NULL.
- **Relances** : `2` → 2 ; `oui`, `x` → 1 ; vide → NULL. Si la colonne est vide et que le statut dit
  « relancé Nx », on prend N (tracé) ; si les deux se contredisent, la colonne fait foi (tracé).
- **Dates** : ordre jour/mois ; sans année, 2026 (tracé). `date_envoi` = date du devis pour les statuts
  `envoye`, `signe` et `refuse` (le suivi n'a pas de date d'envoi).
- **Montants** : pris comme HT hors pose (hypothèse du contrat). `total_tva` et `total_ttc` sont calculés
  quand le taux est connu, NULL sinon.
- **Doublons** : les 3 lignes marquées `DOUBLON` sont supprimées (tracées, action `ignoree`) ; les lignes
  marquées `doublon ?` sont gardées et signalées.
- **Lignes de devis** : aucune pour le suivi, qui ne donne pas les quantités. Les vieux devis PDF donnent des
  lignes (`3 x Porte-fenêtre PVC` → produit, quantité 3, prix unitaire = montant / quantité ; `Pose et dépose`,
  `Pose incluse ?` → pose). Elles ne sont rattachées à un devis que si le numéro du PDF, normalisé comme dans
  le suivi, y existe pour le même client ; sinon rien n'est rattaché (anomalie à vérifier). Toutes les lignes
  lues sont dans `data/clean/devis_pdf/lignes_extraites.csv`. Totaux, TVA et attestation sont contrôlés,
  jamais corrigés.
- **Factures fournisseurs** : pas d'OCR ; les 6 factures sont saisies à la main dans `data/manual/`
  (`confiance_ocr` = 1.0, saisie vérifiée). `fichier_source` est le nom exact du scan dans `data/raw`, retrouvé
  par son numéro ; les noms dont l'accent a été abîmé au dézippage ne sont pas renommés mais signalés.
  Contrôlés sans correction : somme des lignes = HT, HT × 20 % = TVA, HT + TVA = TTC, présence dans l'export
  compta (`piece_ref`), mentions manuscrites (« voir avoir », paiement daté d'avant la facture).
  Les réfs lues (`FENPVC2V`, `PF PVC`…) vont dans `produits_alias` (source `facture`).
- **Réfs produits** : une écriture est rattachée à une réf de Bruno si elle égale sa réf ou sa désignation à la
  casse, aux accents, aux espaces et à la ponctuation près ; sinon elle est signalée.
- **Clients** : même nom à la casse, aux accents et aux espaces près = même client ; `nom_source` garde les
  variantes. `ville` reste NULL : le suivi donne la ville du chantier, pas celle du client.
- **Chantiers** : un client dans une ville. `etage_sans_ascenseur` est vrai quand un devis du chantier porte
  la remarque « 3e étage sans asc. » (tracé), NULL sinon.
- **Poses** : `jour` en toutes lettres (`lun` → `lundi`) ; semaine `S12` → 12.
- **Compta** : montants chargés tels quels, aucun sens débit / crédit n'est inversé ; `devis_id` reste NULL
  (pas de rapprochement par déduction).
- **Valeurs brutes** : chaque colonne nettoyée a sa colonne `<colonne>_source`.

## 3. Conversions de format

Valeurs nettoyées sans hypothèse ; la valeur brute reste dans la colonne `<colonne>_source`.

| Fichier | Champ | Conversion | Nb | Exemples |
|---|---|---|---|---|
| 2-Referentiels-Ateliers-Michel.xlsx | coef_marge | texte converti en nombre | 14 | `1,45` → `1.45` ; `1,50` → `1.5` ; `1,40` → `1.4` |
| 2-Referentiels-Ateliers-Michel.xlsx | coef_thermique | texte converti en nombre | 12 | `1,30` → `1.3` ; `1,40` → `1.4` ; `1,10` → `1.1` |
| 2-Referentiels-Ateliers-Michel.xlsx | majoration_pct | pourcentage texte converti en nombre | 9 | `0,0%` → `0` ; `25,0%` → `25` ; `15,0%` → `15` |
| 2-Referentiels-Ateliers-Michel.xlsx | prix_achat_ht | texte converti en nombre | 14 | `420,00 €` → `420` ; `980,00 €` → `980` ; `1 450,00 €` → `1450` |
| 2-Referentiels-Ateliers-Michel.xlsx | prix_vente_ht | texte converti en nombre | 14 | `609,00 €` → `609` ; `1 470,00 €` → `1470` ; `2 030,00 €` → `2030` |
| 2-Referentiels-Ateliers-Michel.xlsx | remise_pct | pourcentage texte converti en nombre | 5 | `8` → `8` ; `5` → `5` ; `6` → `6` |
| 2-Referentiels-Ateliers-Michel.xlsx | taux_horaire_pose_ht | texte converti en nombre | 14 | `55,00 €` → `55` ; `60,00 €` → `60` |
| 2-Referentiels-Ateliers-Michel.xlsx | taux_tva | pourcentage texte converti en nombre | 9 | `5,5%` → `5.5` ; `10,0%` → `10` ; `20,0%` → `20` |
| 2-Referentiels-Ateliers-Michel.xlsx | temps_pose_h | texte converti en nombre | 14 | `2,5 h` → `2.5` ; `4,5 h` → `4.5` ; `4,0 h` → `4` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | date_creation | date texte convertie en ISO | 41 | `17-10-26` → `2026-10-17` ; `29-01-26` → `2026-01-29` ; `06-10-26` → `2026-10-06` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | id | numéro mis au format D2026-XXX | 51 | `D2` → `D2026-002` ; `D4` → `D2026-004` ; `D5` → `D2026-005` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | nb_relances | « x » / « oui » compté comme 1 relance | 37 | `x` → `1` ; `oui` → `1` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | prix_vente_ht | texte converti en nombre | 3 | `2380€` → `2380` ; `890€` → `890` ; `780€` → `780` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | statut | statut ramené à la liste du contrat | 64 | `signé` → `signe` ; `envoyé` → `envoye` ; `SIGNE` → `signe` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | taux_tva | TVA texte convertie en % | 75 | `5,5 RGE` → `5.5` ; `20` → `20` ; `10%` → `10` |
| SUIVI DEVIS 2026 v3 FINAL (2).xlsx | total_ht | montant texte converti en nombre | 57 | `2910` → `2910` ; `8 330€` → `8330` ; `16 845€` → `16845` |
| export_compta_2026_cabinet.csv | credit | montant à virgule décimale converti | 106 | `7525,08` → `7525.08` ; `558,97` → `558.97` ; `896,36` → `896.36` |
| export_compta_2026_cabinet.csv | date_ecriture | date AAAAMMJJ convertie en ISO | 219 | `20261022` → `2026-10-22` ; `20260623` → `2026-06-23` ; `20260701` → `2026-07-01` |
| export_compta_2026_cabinet.csv | debit | montant à virgule décimale converti | 114 | `3503,91` → `3503.91` ; `5478,11` → `5478.11` ; `2518,08` → `2518.08` |
| planning poses 2026.xlsx | jour | jour écrit en toutes lettres | 93 | `mer` → `mercredi` ; `ven` → `vendredi` ; `lun` → `lundi` |

## 4. Doublons

### Lignes `DOUBLON` supprimées

| Ligne | Devis | Constat |
|---|---|---|
| 30 | D2026-026 | ligne marquée DOUBLON supprimée, identique à la ligne 29 |
| 39 | D2026-034 | ligne marquée DOUBLON supprimée, identique à la ligne 38 |
| 45 | D2026-039 | ligne marquée DOUBLON supprimée, identique à la ligne 44 |

### Doublons possibles et remarques « doublon ? » (gardés, à vérifier)

| Ligne | Devis | Constat |
|---|---|---|
| 10 | D2026-008 | même client, objet et montant que D2026-089 |
| 16 | D2026-014 | aucune ligne avec même client, objet et montant |
| 19 | D2026-017 | aucune ligne avec même client, objet et montant |
| 32 | D2026-028 | aucune ligne avec même client, objet et montant |
| 36 | D2026-032 | aucune ligne avec même client, objet et montant |
| 37 | D2026-033 | aucune ligne avec même client, objet et montant |
| 43 | D2026-038 | aucune ligne avec même client, objet et montant |
| 44 | D2026-039 | sa jumelle (ligne 45, marquée DOUBLON) a été supprimée |
| 60 | D2026-053 | aucune ligne avec même client, objet et montant |
| 73 | D2026-065 | aucune ligne avec même client, objet et montant |
| 76 | D2026-068 | même client, objet et montant que D2026-094 |
| 77 | D2026-069 | aucune ligne avec même client, objet et montant |
| 78 | D2026-070 | aucune ligne avec même client, objet et montant |
| 90 | D2026-082 | aucune ligne avec même client, objet et montant |
| 91 | D2026-083 | aucune ligne avec même client, objet et montant |
| 96 | D2026-088 | aucune ligne avec même client, objet et montant |
| 97 | D2026-089 | même client, objet et montant que D2026-008 (remarque « doublon ? » de Bruno) |
| 102 | D2026-094 | même client, objet et montant que D2026-068 |

## 5. À vérifier à la main

### 2-Referentiels-Ateliers-Michel.xlsx

#### règle de majoration portant un taux de TVA (3)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 8 | regles | MAJ-CHNT-DEPOSE-07 | taux_tva | 5,5% |
| 9 | regles | MAJ-CHNT-ACCES-08 | taux_tva | 5,5% |
| 10 | regles | MAJ-CHNT-CENTRE-09 | taux_tva | 5,5% |

### SUIVI DEVIS 2026 v3 FINAL (2).xlsx

#### TVA 5,5 % sans mention RGE (20)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 10 | devis | D2026-008 | taux_tva | 5,5 |
| 11 | devis | D2026-009 | taux_tva | 5,5 |
| 13 | devis | D2026-011 | taux_tva | 5,5 |
| 24 | devis | D2026-021 | taux_tva | 5,5 |
| 27 | devis | D2026-024 | taux_tva | 5,5 |
| 33 | devis | D2026-029 | taux_tva | 5,5 |
| 37 | devis | D2026-033 | taux_tva | 5.5% |
| 47 | devis | D2026-041 | taux_tva | 5.5% |
| 51 | devis | D2026-044 | taux_tva | 5.5% |
| 54 | devis | D2026-047 | taux_tva | 5,5 |
| 71 | devis | D2026-063 | taux_tva | 5,5 |
| 73 | devis | D2026-065 | taux_tva | 5,5 |
| 76 | devis | D2026-068 | taux_tva | 5,5 |
| 82 | devis | D2026-074 | taux_tva | 5,5 |
| 84 | devis | D2026-076 | taux_tva | 5.5% |
| 85 | devis | D2026-077 | taux_tva | 5.5% |
| 86 | devis | D2026-078 | taux_tva | 5,5 |
| 90 | devis | D2026-082 | taux_tva | 5.5% |
| 91 | devis | D2026-083 | taux_tva | 5,5 |
| 98 | devis | D2026-090 | taux_tva | 5.5% |

#### TVA absente (10)

| Ligne | Table | Id | Champ |
|---|---|---|---|
| 9 | devis | D2026-007 | taux_tva |
| 23 | devis | D2026-020 | taux_tva |
| 44 | devis | D2026-039 | taux_tva |
| 49 | devis | D2026-042 | taux_tva |
| 52 | devis | D2026-045 | taux_tva |
| 53 | devis | D2026-046 | taux_tva |
| 62 | devis | D2026-055 | taux_tva |
| 72 | devis | D2026-064 | taux_tva |
| 74 | devis | D2026-066 | taux_tva |
| 77 | devis | D2026-069 | taux_tva |

#### TVA inconnue (?) (10)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 28 | devis | D2026-025 | taux_tva | ? |
| 38 | devis | D2026-034 | taux_tva | ? |
| 42 | devis | D2026-037 | taux_tva | ? |
| 55 | devis | D2026-048 | taux_tva | ? |
| 60 | devis | D2026-053 | taux_tva | ? |
| 75 | devis | D2026-067 | taux_tva | ? |
| 83 | devis | D2026-075 | taux_tva | ? |
| 88 | devis | D2026-080 | taux_tva | ? |
| 89 | devis | D2026-081 | taux_tva | ? |
| 93 | devis | D2026-085 | taux_tva | ? |

#### date Excel, jour et mois peut-être inversés (6)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 25 | devis | D2026-022 | date_creation | 2026-08-01 00:00:00 |
| 51 | devis | D2026-044 | date_creation | 2026-11-06 00:00:00 |
| 58 | devis | D2026-051 | date_creation | 2026-01-12 00:00:00 |
| 59 | devis | D2026-052 | date_creation | 2026-05-09 00:00:00 |
| 74 | devis | D2026-066 | date_creation | 2026-07-12 00:00:00 |
| 87 | devis | D2026-079 | date_creation | 2026-03-04 00:00:00 |

#### relances différentes entre la colonne et le statut (la colonne fait foi) (4)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 15 | devis | D2026-013 | nb_relances | relance=x ; statut=relancé 2x |
| 43 | devis | D2026-038 | nb_relances | relance=oui ; statut=relancé 2x |
| 73 | devis | D2026-065 | nb_relances | relance=oui ; statut=relancé 2x |
| 98 | devis | D2026-090 | nb_relances | relance=x ; statut=relancé 2x |

#### statut vide (inconnu) (22)

| Ligne | Table | Id | Champ |
|---|---|---|---|
| 6 | devis | D2026-004 | statut |
| 8 | devis | D2026-006 | statut |
| 9 | devis | D2026-007 | statut |
| 12 | devis | D2026-010 | statut |
| 13 | devis | D2026-011 | statut |
| 14 | devis | D2026-012 | statut |
| 23 | devis | D2026-020 | statut |
| 33 | devis | D2026-029 | statut |
| 40 | devis | D2026-035 | statut |
| 41 | devis | D2026-036 | statut |
| 44 | devis | D2026-039 | statut |
| 46 | devis | D2026-040 | statut |
| 50 | devis | D2026-043 | statut |
| 56 | devis | D2026-049 | statut |
| 60 | devis | D2026-053 | statut |
| 66 | devis | D2026-059 | statut |
| 70 | devis | D2026-062 | statut |
| 71 | devis | D2026-063 | statut |
| 78 | devis | D2026-070 | statut |
| 80 | devis | D2026-072 | statut |
| 83 | devis | D2026-075 | statut |
| 103 | devis | D2026-095 | statut |

### devis_Pasquier_3.pdf

#### TTC différent de HT + TVA (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-099 | total_ttc | 15682.57 | 15682.58 € attendus |

#### TVA réduite avec attestation non fournie (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-099 | taux_tva | Attestation : NON FOURNIE | 5.5% |

#### nom du fichier différent du client du PDF (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-099 | client | Mme Bertrand-Lemoine | Pasquier |

#### numéro du PDF absent du suivi, aucun rattachement (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-099 | devis_id | D2026-099 / Mme Bertrand-Lemoine / Beaucouzé | D2026-099 |

### devis_Pasquier_5.pdf

#### nom du fichier différent du client du PDF (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-018 | client | Mairie de Saint-Sylvain | Pasquier |

#### numéro du PDF présent dans le suivi pour un autre client, aucun rattachement (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D2026-018 | devis_id | D2026-018 / Mairie de Saint-Sylvain / Avrillé | D2026-018 (Mme Pasquier) |

### devis_Saint-Sylvain_4.pdf

#### TVA réduite avec attestation non fournie (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D98 | taux_tva | Attestation : NON FOURNIE | 5.5% |

#### nom du fichier différent du client du PDF (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D98 | client | M. Le Goff | Saint-Sylvain |

#### numéro du PDF absent du suivi, aucun rattachement (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | D98 | devis_id | D98 / M. Le Goff / Montreuil-Juigné | D2026-098 |

### devis_Tilleuls_1.pdf

#### nom du fichier différent du client du PDF (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | DV90 | client | Mme Nguyen | Tilleuls |

#### numéro du PDF au format inconnu, aucun rattachement au suivi (1)

| Table | Id | Champ | Valeur brute |
|---|---|---|---|
| lignes_devis | DV90 | devis_id | DV90 / Mme Nguyen / Brissac |

### devis_Tilleuls_2.pdf

#### ligne sans montant (pose peut-être incluse) (1)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 5 | lignes_devis | DV31 | total_ht | - |

#### nom du fichier différent du client du PDF (1)

| Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|
| lignes_devis | DV31 | client | M. Rouxel | Tilleuls |

#### numéro du PDF au format inconnu, aucun rattachement au suivi (1)

| Table | Id | Champ | Valeur brute |
|---|---|---|---|
| lignes_devis | DV31 | devis_id | DV31 / M. Rouxel / Avrillé |

### export_compta_2026_cabinet.csv

#### avoir fournisseur passé au débit comme un achat (28)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 4 | ecritures_compta | FA2284 | debit | Debit=3503,91 ; Credit= |
| 8 | ecritures_compta | FA7227 | debit | Debit=3932,08 ; Credit= |
| 15 | ecritures_compta | FA4977 | debit | Debit=3771,19 ; Credit= |
| 27 | ecritures_compta | FA1440 | debit | Debit=5362,67 ; Credit= |
| 37 | ecritures_compta | FA9499 | debit | Debit=2387,95 ; Credit= |
| 45 | ecritures_compta | FA9454 | debit | Debit=8374,91 ; Credit= |
| 53 | ecritures_compta | FA5873 | debit | Debit=1618,95 ; Credit= |
| 63 | ecritures_compta | FA9115 | debit | Debit=1580,42 ; Credit= |
| 68 | ecritures_compta | FA6744 | debit | Debit=1952,11 ; Credit= |
| 70 | ecritures_compta | FA9720 | debit | Debit=7264,53 ; Credit= |
| 77 | ecritures_compta | FA1040 | debit | Debit=4135,89 ; Credit= |
| 81 | ecritures_compta | FA1752 | debit | Debit=8055,86 ; Credit= |
| 85 | ecritures_compta | FA1848 | debit | Debit=6007,42 ; Credit= |
| 86 | ecritures_compta | FA8032 | debit | Debit=6555,82 ; Credit= |
| 93 | ecritures_compta | FA8210 | debit | Debit=155,59 ; Credit= |
| 98 | ecritures_compta | FA5668 | debit | Debit=2293,65 ; Credit= |
| 109 | ecritures_compta | FA2083 | debit | Debit=2994,61 ; Credit= |
| 122 | ecritures_compta | FA5444 | debit | Debit=3793,01 ; Credit= |
| 127 | ecritures_compta | FA9083 | debit | Debit=4218,23 ; Credit= |
| 130 | ecritures_compta | FA2703 | debit | Debit=7653,13 ; Credit= |
| 132 | ecritures_compta | FA7102 | debit | Debit=8083,80 ; Credit= |
| 133 | ecritures_compta | FA7461 | debit | Debit=5260,47 ; Credit= |
| 156 | ecritures_compta | FA9614 | debit | Debit=3819,57 ; Credit= |
| 165 | ecritures_compta | FA4084 | debit | Debit=8532,22 ; Credit= |
| 168 | ecritures_compta | FA3137 | debit | Debit=3039,07 ; Credit= |
| 172 | ecritures_compta | FA8157 | debit | Debit=8784,68 ; Credit= |
| 207 | ecritures_compta | FA6343 | debit | Debit=856,28 ; Credit= |
| 210 | ecritures_compta | FA2641 | debit | Debit=5134,02 ; Credit= |

#### banque, sens inhabituel (14)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 33 | ecritures_compta | REL31 | credit | Debit= ; Credit=6338,58 | VIR CLIENT au crédit, attendu au débit |
| 51 | ecritures_compta | REL49 | credit | Debit= ; Credit=2420,19 | VIR CLIENT au crédit, attendu au débit |
| 66 | ecritures_compta | REL64 | debit | Debit=993,55 ; Credit= | LOYER ATELIER au débit, attendu au crédit |
| 67 | ecritures_compta | REL65 | debit | Debit=2424,31 ; Credit= | CB CARBURANT au débit, attendu au crédit |
| 76 | ecritures_compta | REL74 | debit | Debit=5731,96 ; Credit= | CB CARBURANT au débit, attendu au crédit |
| 110 | ecritures_compta | REL108 | debit | Debit=6591,23 ; Credit= | CB CARBURANT au débit, attendu au crédit |
| 119 | ecritures_compta | REL117 | debit | Debit=102,91 ; Credit= | CB CARBURANT au débit, attendu au crédit |
| 146 | ecritures_compta | REL144 | debit | Debit=7486,92 ; Credit= | LOYER ATELIER au débit, attendu au crédit |
| 150 | ecritures_compta | REL148 | debit | Debit=8153,30 ; Credit= | URSSAF au débit, attendu au crédit |
| 157 | ecritures_compta | REL155 | debit | Debit=7170,03 ; Credit= | FRAIS BANCAIRES au débit, attendu au crédit |
| 163 | ecritures_compta | REL161 | debit | Debit=8422,04 ; Credit= | LOYER ATELIER au débit, attendu au crédit |
| 186 | ecritures_compta | REL184 | debit | Debit=8481,16 ; Credit= | URSSAF au débit, attendu au crédit |
| 203 | ecritures_compta | REL201 | debit | Debit=3601,65 ; Credit= | CB CARBURANT au débit, attendu au crédit |
| 220 | ecritures_compta | REL218 | credit | Debit= ; Credit=7815,33 | VIR CLIENT au crédit, attendu au débit |

#### débit et crédit remplis sur la même écriture (même montant) (10)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 11 | ecritures_compta | REL9 | debit | Debit=896,36 ; Credit=896,36 |
| 48 | ecritures_compta | REL46 | debit | Debit=6657,50 ; Credit=6657,50 |
| 71 | ecritures_compta | REL69 | debit | Debit=1581,93 ; Credit=1581,93 |
| 74 | ecritures_compta | REL72 | debit | Debit=6425,64 ; Credit=6425,64 |
| 82 | ecritures_compta | REL80 | debit | Debit=225,23 ; Credit=225,23 |
| 100 | ecritures_compta | REL98 | debit | Debit=566,76 ; Credit=566,76 |
| 113 | ecritures_compta | REL111 | debit | Debit=4693,63 ; Credit=4693,63 |
| 169 | ecritures_compta | REL167 | debit | Debit=8275,52 ; Credit=8275,52 |
| 181 | ecritures_compta | REL179 | debit | Debit=6614,65 ; Credit=6614,65 |
| 205 | ecritures_compta | REL203 | debit | Debit=8751,71 ; Credit=8751,71 |

#### virement sans client identifié (« ? ») (8)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 33 | ecritures_compta | REL31 | libelle | VIR CLIENT ? |
| 51 | ecritures_compta | REL49 | libelle | VIR CLIENT ? |
| 60 | ecritures_compta | REL58 | libelle | VIR CLIENT ? |
| 162 | ecritures_compta | REL160 | libelle | VIR CLIENT ? |
| 176 | ecritures_compta | REL174 | libelle | VIR CLIENT ? |
| 182 | ecritures_compta | REL180 | libelle | VIR CLIENT ? |
| 201 | ecritures_compta | REL199 | libelle | VIR CLIENT ? |
| 220 | ecritures_compta | REL218 | libelle | VIR CLIENT ? |

#### écriture sans montant (9)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 35 | ecritures_compta | REL33 | debit | Debit= ; Credit= |
| 89 | ecritures_compta | REL87 | debit | Debit= ; Credit= |
| 124 | ecritures_compta | REL122 | debit | Debit= ; Credit= |
| 135 | ecritures_compta | REL133 | debit | Debit= ; Credit= |
| 162 | ecritures_compta | REL160 | debit | Debit= ; Credit= |
| 173 | ecritures_compta | REL171 | debit | Debit= ; Credit= |
| 178 | ecritures_compta | REL176 | debit | Debit= ; Credit= |
| 182 | ecritures_compta | REL180 | debit | Debit= ; Credit= |
| 189 | ecritures_compta | REL187 | debit | Debit= ; Credit= |

### factures_saisies.csv

#### facture absente de l'export compta (6)

| Ligne | Table | Id | Champ | Valeur brute |
|---|---|---|---|---|
| 2 | factures | FA4288 | id | FA4288 |
| 3 | factures | F-1123 | id | F-1123 |
| 4 | factures | F-9694 | id | F-9694 |
| 5 | factures | FA5369 | id | FA5369 |
| 6 | factures | 2026/5758 | id | 2026/5758 |
| 7 | factures | FA9615 | id | FA9615 |

#### mention manuscrite « voir avoir » (2)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 5 | factures | FA5369 | mention_manuscrite | voir avoir | avoir à rapprocher |
| 7 | factures | FA9615 | mention_manuscrite | voir avoir | avoir à rapprocher |

#### paiement noté avant la date de la facture (1)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 6 | factures | 2026/5758 | mention_manuscrite | payé chq 12/03 | facture du 01/09 |

### planning poses 2026.xlsx

#### heures réelles absentes (17)

| Ligne | Table | Id | Champ |
|---|---|---|---|
| 4 | poses | 2 | heures_reelles |
| 5 | poses | 3 | heures_reelles |
| 10 | poses | 8 | heures_reelles |
| 23 | poses | 21 | heures_reelles |
| 25 | poses | 23 | heures_reelles |
| 27 | poses | 25 | heures_reelles |
| 28 | poses | 26 | heures_reelles |
| 30 | poses | 28 | heures_reelles |
| 32 | poses | 30 | heures_reelles |
| 34 | poses | 32 | heures_reelles |
| 58 | poses | 56 | heures_reelles |
| 65 | poses | 63 | heures_reelles |
| 67 | poses | 65 | heures_reelles |
| 78 | poses | 76 | heures_reelles |
| 79 | poses | 77 | heures_reelles |
| 88 | poses | 86 | heures_reelles |
| 97 | poses | 95 | heures_reelles |

#### poseur sur deux chantiers le même jour (12)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 11 | poses | 9 | equipe | Bruno | Bruno le 2026-01-26, aussi pose 10 |
| 12 | poses | 10 | equipe | Bruno | Bruno le 2026-01-26, aussi pose 9 |
| 18 | poses | 16 | equipe | Kevin | Kevin le 2026-02-17, aussi pose 17 |
| 19 | poses | 17 | equipe | Kevin | Kevin le 2026-02-17, aussi pose 16 |
| 24 | poses | 22 | equipe | Théo | Théo le 2026-03-02, aussi pose 23 |
| 25 | poses | 23 | equipe | Théo | Théo le 2026-03-02, aussi pose 22 |
| 28 | poses | 26 | equipe | Kevin | Kevin le 2026-03-17, aussi pose 27 |
| 29 | poses | 27 | equipe | Kevin | Kevin le 2026-03-17, aussi pose 26 |
| 47 | poses | 45 | equipe | Théo | Théo le 2026-05-15, aussi pose 46 |
| 48 | poses | 46 | equipe | Théo | Théo le 2026-05-15, aussi pose 45 |
| 81 | poses | 79 | equipe | Théo | Théo le 2026-08-18, aussi pose 81 |
| 83 | poses | 81 | equipe | Théo | Théo le 2026-08-18, aussi pose 79 |

### scan_Nume╠ürisation_20260392.jpg

#### nom du scan abîmé au dézippage (accent), fichier non renommé (1)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 4 | factures | F-9694 | fichier_source | scan_Nume╠ürisation_20260392.jpg | nom d'origine scan_Numérisation_20260392.jpg |

### scan_Nume╠ürisation_20260695.jpg

#### nom du scan abîmé au dézippage (accent), fichier non renommé (1)

| Ligne | Table | Id | Champ | Valeur brute | Détail |
|---|---|---|---|---|---|
| 6 | factures | 2026/5758 | fichier_source | scan_Nume╠ürisation_20260695.jpg | nom d'origine scan_Numérisation_20260695.jpg |

## 6. Corrigées par hypothèse

### SUIVI DEVIS 2026 v3 FINAL (2).xlsx

#### date sans année (33)

D2026-002, D2026-003, D2026-006, D2026-011, D2026-017, D2026-018, D2026-021, D2026-024, D2026-032, D2026-035, D2026-040, D2026-041, D2026-042, D2026-045, D2026-046, D2026-048, D2026-053, D2026-056, D2026-060, D2026-064, D2026-065, D2026-068, D2026-069, D2026-070, D2026-072, D2026-074, D2026-075, D2026-077, D2026-081, D2026-082, D2026-090, D2026-094, D2026-095

#### note retirée du nom du fournisseur (1)

FEN-BOIS-2V

#### prix approximatif (« ~ ») pris tel quel (3)

PE-ALU, VR-ELEC, VB-BOIS

#### relances lues dans le statut (colonne relance vide) (2)

D2026-022, D2026-093

#### statut « ok » pris pour signé (à confirmer) (9)

D2026-028, D2026-037, D2026-042, D2026-050, D2026-051, D2026-073, D2026-078, D2026-087, D2026-094

#### étage sans ascenseur déduit de la remarque du devis (9)

CHA-004, CHA-054, CHA-064, CHA-017, CHA-030, CHA-012, CHA-003, CHA-008, CHA-019

## 7. Lignes écartées

### SUIVI DEVIS 2026 v3 FINAL (2).xlsx

#### ligne vide (3)

| Ligne | Table |
|---|---|
| 20 | devis |
| 48 | devis |
| 67 | devis |

## 8. Signaux métier (pour les autres axes)

Ce ne sont pas des erreurs de saisie, mais des faits utiles aux alertes et au tableau de bord.

- Vue `v_tableau_de_bord` : taux de signature **0,81** (signés / (signés + refusés)), CA signé **157 238,00 € HT**, CA prévu **210 450,00 € HT** (devis envoyés, non pondéré).
- Vue `v_devis_sans_reponse` : devis envoyés sans réponse depuis 15 jours ou plus, calculée au jour de la requête (non reprise ici pour garder le rapport reproductible).
- Devis à 5,5 % sans mention RGE : **20**.
- Poses avec heures réelles > prévues : **42**, dont **32** à +25 % ou plus.
- Écritures de vente (VE) : **85**, total au crédit **408 199,30 €** (HT ou TTC : non précisé). Aucune facture ne cite de n° de devis.

## 9. Exports pour le graphe (P2)

Produits, fournisseurs, règles et accords ne sont pas dans la base SQL (contrat §1) : ils sont fournis en CSV, colonnes nommées comme au §3. Taux et remises en %.

| Fichier | Lignes |
|---|---|
| data/clean/graphe/produits.csv | 22 |
| data/clean/graphe/fournisseurs.csv | 9 |
| data/clean/graphe/regles.csv | 9 |
| data/clean/graphe/accords.csv | 5 |

## 10. Fichiers sources

Lus en lecture seule ; empreintes SHA-256 vérifiées identiques avant et après l'exécution.

| Fichier (sous data/) | SHA-256 |
|---|---|
| raw/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/SUIVI DEVIS 2026 v3 FINAL (2).xlsx | afac9c0743b01080394c6ea2e4c4f6114d3d7ccc65c2946b6ac897469cf6cf6c |
| raw/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/planning poses 2026.xlsx | 0a0756c99b1dead3327f1b45ac73a46a48cc3777b8856eec8d03873955ee7d78 |
| raw/3-Donnees-Ateliers-Michel-FICTIF/02-Comptabilite/export_compta_2026_cabinet.csv | 51ed9d9f47dd99a4e39014267de1f3f1f499e950ab89b2edc16a7d07b94aec69 |
| raw/2-Referentiels-Ateliers-Michel.xlsx | ac4ed46450b1f815299cf61c82bd4186b4762535c182cd44008d39941692cc48 |
| raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens/devis_Pasquier_3.pdf | cd76f376f0c6fa1bc1ecff90f9525bda5a99ac80ba41e0b66f98b339f4c27f0d |
| raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens/devis_Pasquier_5.pdf | f9e1b97115214c8b286b170b8f2e93311a4492eed149dc0b59d07b7bd43a852e |
| raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens/devis_Saint-Sylvain_4.pdf | e0e12c32b73de8b1782eb22da2c146d29beb04a08da18674e6a1de2c27759008 |
| raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens/devis_Tilleuls_1.pdf | 8814f1db0c02fc220f34b7df29855304530761b1945ec43e22a61d5a25d91e0d |
| raw/3-Donnees-Ateliers-Michel-FICTIF/04-Devis-anciens/devis_Tilleuls_2.pdf | 6a5112b4f019a150396e28f10cda03d367427a6f7761bacbca6b4303ffb36bcc |
| manual/factures_saisies.csv | d248866a934b806d39db7b2a5671fec1403de97751482c3d632a8cb7143f9082 |
| manual/lignes_facture_saisies.csv | 8228f2268ec02ab380c5044d9f6f3b9cc95a9d6b8342ee727b1295d42becd1c1 |
