# Rapport qualité des données : Ateliers Michel

> Généré par `python -m src.ingest.run_all` : ne pas modifier à la main, il est réécrit à chaque exécution. Données fictives (exercice pédagogique HETIC).

## 1. Synthèse

- **739** anomalies enregistrées (table `anomalies`), dont **219** à trancher à la main.
- **3** doublons exacts de devis conservés et marqués ; la vue `v_devis` les exclut.

| Table | Lignes |
|---|---|
| accords | 5 |
| anomalies | 739 |
| chantiers | 86 |
| clients | 12 |
| devis | 98 |
| devis_ouvrages | 182 |
| ecritures_compta | 219 |
| fournisseur_alias | 9 |
| fournisseurs | 6 |
| pose_poseurs | 122 |
| poses | 109 |
| poseurs | 4 |
| produits | 22 |
| regles | 9 |

Anomalies par source et par type :

| Source | ambigu | correction | doublon | incoherence | valeur_manquante | À trancher |
|---|---|---|---|---|---|---|
| compta | 8 | 0 | 0 | 52 | 9 | 69 |
| devis | 48 | 365 | 7 | 4 | 48 | 101 |
| poses | 49 | 0 | 0 | 0 | 17 | 29 |
| referentiel | 8 | 105 | 0 | 0 | 11 | 17 |
| tarifs_perso | 3 | 3 | 0 | 0 | 2 | 3 |

## 2. Règles de normalisation appliquées

- **Numéros de devis** : `D2`, `D26`, `2026/7`, `D2026-7` deviennent `D2026-002`, `D2026-026`, `D2026-007`.
- **Dates** : ordre jour/mois (convention française). Sans année (`11/10`), l'année 2026 est ajoutée ;
  `17-10-26` est lu comme le 17/10/2026. Les dates saisies comme vraies dates Excel sont gardées
  telles quelles, mais signalées quand jour et mois ont pu être inversés (jour ≤ 12).
- **Montants** : `8 330€`, `8600 €`, `1 470,00 €` deviennent des nombres. Les montants des devis sont HT
  (ce sont des multiples exacts des prix de vente de l'onglet « tarifs perso »).
- **TVA** : stockée en fraction (`0.055`, `0.10`, `0.20`). `RGE` dans la cellule donne `mention_rge = 1`.
  `?` ou vide : taux **NULL**, rien n'est déduit.
- **Statuts** : liste fermée `envoye`, `en_attente`, `signe`, `perdu`, `a_refaire`, `inconnu`.
  `signé`, `SIGNE` et `ok` donnent `signe` (`ok` est toujours signalé) ; `relancé 2x` donne `envoye`
  avec `nb_relances = 2` ; vide donne `inconnu`.
- **Relances** : vide = 0, `x` ou `oui` = 1, un chiffre = ce chiffre. Si le statut indique un nombre
  de relances, il prime et l'écart éventuel est signalé.
- **Clients** : même nom à la casse ou aux accents près = même client (`MME PASQUIER` = `Mme Pasquier`).
  Un chantier = un client dans une ville (les sources n'ont pas d'adresse).
- **Poses** : date reconstruite à partir de 2026, de la semaine ISO (`S12`) et du jour (`mar`, `Mardi`…).
  `Kevin + Théo` donne deux poseurs. L'intérim est anonyme : il est exclu du contrôle des conflits.
- **Compta** : montants chargés tels quels, **aucun sens débit/crédit n'est inversé** ; les écritures
  suspectes sont signalées.
- **Fournisseurs** : aucun rattachement automatique entre les noms de la compta ou des tarifs perso et
  ceux du référentiel. Le rattachement se fait dans `data/manual/fournisseur_alias.csv`.
- **Doublons** : jamais supprimés. Un doublon exact a `doublon_de` renseigné ; la vue `v_devis` les exclut.
- **Valeurs brutes** : chaque valeur normalisée est accompagnée de sa valeur d'origine (colonnes `*_source`).

## 3. Corrections appliquées

Détail ligne par ligne : table `anomalies` (type `correction`).

| Source | Champ | Correction | Nb | Exemples |
|---|---|---|---|---|
| devis | client | Nom de client normalisé | 5 | `MME PASQUIER` → `Mme Pasquier` ; `M. DROUET` → `M. Drouet` ; `M. ROUXEL` → `M. Rouxel` |
| devis | date | Date jj-mm-aa convertie en ISO | 21 | `17-10-26` → `2026-10-17` ; `29-01-26` → `2026-01-29` ; `06-10-26` → `2026-10-06` |
| devis | date | Date sans année : 2026 ajoutée (ordre jour/mois) | 33 | `11/10` → `2026-10-11` ; `10/11` → `2026-11-10` ; `30/11` → `2026-11-30` |
| devis | date | Date texte convertie en ISO | 22 | `17/02/2026` → `2026-02-17` ; `08/02/2026` → `2026-02-08` ; `27/02/2026` → `2026-02-27` |
| devis | montant | Montant texte converti en nombre | 59 | `2910` → `2910` ; `8 330€` → `8330` ; `16 845€` → `16845` |
| devis | numero | Numéro mis au format D2026-XXX | 53 | `D2` → `D2026-002` ; `D4` → `D2026-004` ; `D5` → `D2026-005` |
| devis | relance | Relance « x » / « oui » comptée comme 1 | 37 | `x` → `1` ; `oui` → `1` |
| devis | statut | Statut normalisé | 59 | `signé` → `signe` ; `envoyé` → `envoye` ; `SIGNE` → `signe` |
| devis | tva | TVA texte convertie en taux (fraction) | 76 | `5,5 RGE` → `0.055` ; `20` → `0.2` ; `10%` → `0.1` |
| referentiel | coef_marge | Texte converti en nombre | 14 | `1,45` → `1.45` ; `1,50` → `1.5` ; `1,40` → `1.4` |
| referentiel | prix_achat_ht | Texte converti en nombre | 14 | `420,00 €` → `420` ; `980,00 €` → `980` ; `1 450,00 €` → `1450` |
| referentiel | prix_vente_ht | Texte converti en nombre | 14 | `609,00 €` → `609` ; `1 470,00 €` → `1470` ; `2 030,00 €` → `2030` |
| referentiel | taux_horaire_ht | Texte converti en nombre | 14 | `55,00 €` → `55` ; `60,00 €` → `60` |
| referentiel | taux_majoration_pose | Pourcentage converti en fraction | 9 | `0,0%` → `0` ; `25,0%` → `0.25` ; `15,0%` → `0.15` |
| referentiel | taux_remise | Pourcentage converti en fraction | 5 | `8` → `0.08` ; `5` → `0.05` ; `6` → `0.06` |
| referentiel | taux_tva | Pourcentage converti en fraction | 9 | `5,5%` → `0.055` ; `10,0%` → `0.1` ; `20,0%` → `0.2` |
| referentiel | temps_pose_h | Texte converti en nombre | 14 | `2,5 h` → `2.5` ; `4,5 h` → `4.5` ; `4,0 h` → `4` |
| referentiel | uw | Texte converti en nombre | 12 | `1,30` → `1.3` ; `1,40` → `1.4` ; `1,10` → `1.1` |
| tarifs_perso | prix_vente_ht | Texte converti en nombre | 3 | `2380€` → `2380` ; `890€` → `890` ; `780€` → `780` |

## 4. Doublons

### Doublons exacts (conservés, `doublon_de` renseigné)

Même numéro, date, client, ville, objet, montant, TVA et statut.

| Ligne | N° brut | N° | Doublon de la ligne | Client | Montant HT | Différences |
|---|---|---|---|---|---|---|
| 30 | D26 | D2026-026 | 29 | M. Drouet | 3615 | diffère seulement par : relance_source, remarque |
| 39 | D2026-034 | D2026-034 | 38 | M. Hamon | 9900 | diffère seulement par : relance_source, remarque |
| 45 | D39 | D2026-039 | 44 | M. Hamon | 12922 | diffère seulement par : relance_source, remarque |

### Doublons possibles (à trancher)

Même client, même objet et même montant, mais numéros (et villes ou dates) différents.

| Ligne | Devis | N° brut | À comparer |
|---|---|---|---|
| 10 | D2026-008 · Mme Bertrand-Lemoine | D8 | à comparer avec la ligne 97 |
| 97 | D2026-089 · Mme Bertrand-Lemoine | D89 | à comparer avec la ligne 10 |
| 76 | D2026-068 · Mme Pasquier | 2026/68 | à comparer avec la ligne 102 |
| 102 | D2026-094 · Mme Pasquier | D2026-094 | à comparer avec la ligne 76 |

### Remarques « doublon ? » de Bruno sans ligne semblable (à trancher)

Aucune autre ligne n'a le même client, le même objet et le même montant.

| Ligne | Devis |
|---|---|
| 16 | D2026-014 · M. Rouxel |
| 19 | D2026-017 · Mairie de Saint-Sylvain |
| 32 | D2026-028 · M. Drouet |
| 36 | D2026-032 · Copro. Résidence du Lac |
| 37 | D2026-033 · Mme Chauvin |
| 43 | D2026-038 · Mme Nguyen |
| 60 | D2026-053 · Mairie de Saint-Sylvain |
| 73 | D2026-065 · Copro. Résidence du Lac |
| 77 | D2026-069 · Mme Nguyen |
| 78 | D2026-070 · Mme Pasquier |
| 90 | D2026-082 · M. Le Goff |
| 91 | D2026-083 · M. Hamon |
| 96 | D2026-088 · Mme Nguyen |

## 5. Cas à trancher à la main

Regroupés par source et par type de problème. La colonne « Ligne » renvoie au fichier brut (numéro de ligne Excel, ou du CSV pour la compta).

### Suivi des devis

#### Date Excel : jour et mois peut-être inversés (6)

| Ligne | Repère | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|---|
| 25 | D2026-022 · Mairie de Saint-Sylvain | date | 2026-08-01 00:00:00 | 2026-08-01 |
| 51 | D2026-044 · Mairie de Saint-Sylvain | date | 2026-11-06 00:00:00 | 2026-11-06 |
| 58 | D2026-051 · M. Le Goff | date | 2026-01-12 00:00:00 | 2026-01-12 |
| 59 | D2026-052 · Mme Nguyen | date | 2026-05-09 00:00:00 | 2026-05-09 |
| 74 | D2026-066 · M. Le Goff | date | 2026-07-12 00:00:00 | 2026-07-12 |
| 87 | D2026-079 · Copro. Résidence du Lac | date | 2026-03-04 00:00:00 | 2026-03-04 |

#### Nombre de relances différent entre statut et colonne relance (4)

| Ligne | Repère | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|---|
| 15 | D2026-013 · M. Hamon | relance | statut=relancé 2x ; relance=x | 2 |
| 43 | D2026-038 · Mme Nguyen | relance | statut=relancé 2x ; relance=oui | 2 |
| 73 | D2026-065 · Copro. Résidence du Lac | relance | statut=relancé 2x ; relance=oui | 2 |
| 98 | D2026-090 · M. Rouxel | relance | statut=relancé 2x ; relance=x | 2 |

#### Statut vide (inconnu) (23)

| Ligne | Repère | Champ | Valeur retenue |
|---|---|---|---|
| 6 | D2026-004 · Mme Bertrand-Lemoine | statut | inconnu |
| 8 | D2026-006 · Mme Nguyen | statut | inconnu |
| 9 | D2026-007 · Mme Pasquier | statut | inconnu |
| 12 | D2026-010 · Mme Chauvin | statut | inconnu |
| 13 | D2026-011 · Mme Nguyen | statut | inconnu |
| 14 | D2026-012 · M. et Mme Gaudin | statut | inconnu |
| 23 | D2026-020 · Mme Pasquier | statut | inconnu |
| 33 | D2026-029 · M. Rouxel | statut | inconnu |
| 40 | D2026-035 · M. Rouxel | statut | inconnu |
| 41 | D2026-036 · M. Drouet | statut | inconnu |
| 44 | D2026-039 · M. Hamon | statut | inconnu |
| 45 | D2026-039 · M. Hamon | statut | inconnu |
| 46 | D2026-040 · M. Rouxel | statut | inconnu |
| 50 | D2026-043 · Mme Pasquier | statut | inconnu |
| 56 | D2026-049 · M. et Mme Gaudin | statut | inconnu |
| 60 | D2026-053 · Mairie de Saint-Sylvain | statut | inconnu |
| 66 | D2026-059 · Mme Bertrand-Lemoine | statut | inconnu |
| 70 | D2026-062 · Mme Bertrand-Lemoine | statut | inconnu |
| 71 | D2026-063 · M. Drouet | statut | inconnu |
| 78 | D2026-070 · Mme Pasquier | statut | inconnu |
| 80 | D2026-072 · Mme Pasquier | statut | inconnu |
| 83 | D2026-075 · Mme Pasquier | statut | inconnu |
| 103 | D2026-095 · Mme Bertrand-Lemoine | statut | inconnu |

#### Statut « ok » interprété comme signé (9)

| Ligne | Repère | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|---|
| 32 | D2026-028 · M. Drouet | statut | ok | signe |
| 42 | D2026-037 · M. Le Goff | statut | ok | signe |
| 49 | D2026-042 · M. et Mme Gaudin | statut | ok | signe |
| 57 | D2026-050 · M. Drouet | statut | ok | signe |
| 58 | D2026-051 · M. Le Goff | statut | ok | signe |
| 81 | D2026-073 · Mme Chauvin | statut | ok | signe |
| 86 | D2026-078 · M. Drouet | statut | ok | signe |
| 95 | D2026-087 · Mme Chauvin | statut | ok | signe |
| 102 | D2026-094 · Mme Pasquier | statut | ok | signe |

#### TVA 5,5 % sans mention RGE (20)

| Ligne | Repère | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|---|
| 10 | D2026-008 · Mme Bertrand-Lemoine | tva | 5,5 | 0.055 |
| 11 | D2026-009 · SCI Les Tilleuls | tva | 5,5 | 0.055 |
| 13 | D2026-011 · Mme Nguyen | tva | 5,5 | 0.055 |
| 24 | D2026-021 · M. Le Goff | tva | 5,5 | 0.055 |
| 27 | D2026-024 · M. Hamon | tva | 5,5 | 0.055 |
| 33 | D2026-029 · M. Rouxel | tva | 5,5 | 0.055 |
| 37 | D2026-033 · Mme Chauvin | tva | 5.5% | 0.055 |
| 47 | D2026-041 · M. Hamon | tva | 5.5% | 0.055 |
| 51 | D2026-044 · Mairie de Saint-Sylvain | tva | 5.5% | 0.055 |
| 54 | D2026-047 · Mairie de Saint-Sylvain | tva | 5,5 | 0.055 |
| 71 | D2026-063 · M. Drouet | tva | 5,5 | 0.055 |
| 73 | D2026-065 · Copro. Résidence du Lac | tva | 5,5 | 0.055 |
| 76 | D2026-068 · Mme Pasquier | tva | 5,5 | 0.055 |
| 82 | D2026-074 · Copro. Résidence du Lac | tva | 5,5 | 0.055 |
| 84 | D2026-076 · Mme Nguyen | tva | 5.5% | 0.055 |
| 85 | D2026-077 · M. et Mme Gaudin | tva | 5.5% | 0.055 |
| 86 | D2026-078 · M. Drouet | tva | 5,5 | 0.055 |
| 90 | D2026-082 · M. Le Goff | tva | 5.5% | 0.055 |
| 91 | D2026-083 · M. Hamon | tva | 5,5 | 0.055 |
| 98 | D2026-090 · M. Rouxel | tva | 5.5% | 0.055 |

#### TVA illisible ou « ? » (laissée à NULL) (11)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 28 | D2026-025 · Copro. Résidence du Lac | tva | ? |
| 38 | D2026-034 · M. Hamon | tva | ? |
| 39 | D2026-034 · M. Hamon | tva | ? |
| 42 | D2026-037 · M. Le Goff | tva | ? |
| 55 | D2026-048 · Copro. Résidence du Lac | tva | ? |
| 60 | D2026-053 · Mairie de Saint-Sylvain | tva | ? |
| 75 | D2026-067 · Mairie de Saint-Sylvain | tva | ? |
| 83 | D2026-075 · Mme Pasquier | tva | ? |
| 88 | D2026-080 · M. Rouxel | tva | ? |
| 89 | D2026-081 · SCI Les Tilleuls | tva | ? |
| 93 | D2026-085 · Mme Bertrand-Lemoine | tva | ? |

#### TVA non renseignée (laissée à NULL) (11)

| Ligne | Repère | Champ |
|---|---|---|
| 9 | D2026-007 · Mme Pasquier | tva |
| 23 | D2026-020 · Mme Pasquier | tva |
| 44 | D2026-039 · M. Hamon | tva |
| 45 | D2026-039 · M. Hamon | tva |
| 49 | D2026-042 · M. et Mme Gaudin | tva |
| 52 | D2026-045 · M. et Mme Gaudin | tva |
| 53 | D2026-046 · Mme Bertrand-Lemoine | tva |
| 62 | D2026-055 · Mme Pasquier | tva |
| 72 | D2026-064 · M. Drouet | tva |
| 74 | D2026-066 · M. Le Goff | tva |
| 77 | D2026-069 · Mme Nguyen | tva |

### Planning des poses

#### Heures réelles non saisies (17)

| Ligne | Repère | Champ |
|---|---|---|
| 4 | 2026-01-05 · SCI Les Tilleuls | heures_reelles |
| 5 | 2026-01-09 · Mme Bertrand-Lemoine | heures_reelles |
| 10 | 2026-01-22 · Mme Pasquier | heures_reelles |
| 23 | 2026-02-25 · Mairie de Saint-Sylvain | heures_reelles |
| 25 | 2026-03-02 · SCI Les Tilleuls | heures_reelles |
| 27 | 2026-03-13 · Mme Pasquier | heures_reelles |
| 28 | 2026-03-17 · Mme Pasquier | heures_reelles |
| 30 | 2026-03-26 · Mme Nguyen | heures_reelles |
| 32 | 2026-03-27 · Mme Bertrand-Lemoine | heures_reelles |
| 34 | 2026-03-31 · M. Le Goff | heures_reelles |
| 58 | 2026-06-05 · Mme Pasquier | heures_reelles |
| 65 | 2026-06-22 · Mme Nguyen | heures_reelles |
| 67 | 2026-06-30 · SCI Les Tilleuls | heures_reelles |
| 78 | 2026-08-06 · Copro. Résidence du Lac | heures_reelles |
| 79 | 2026-08-05 · Mme Chauvin | heures_reelles |
| 88 | 2026-09-08 · M. Rouxel | heures_reelles |
| 97 | 2026-10-23 · Mme Nguyen | heures_reelles |

#### Poseur affecté à plusieurs chantiers le même jour (12)

| Ligne | Repère | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|---|
| 11 | 2026-01-26 · M. Rouxel | equipe | Bruno | 2026-01-26 : aussi ligne 12 (14 h prévues au total) |
| 12 | 2026-01-26 · Mme Pasquier | equipe | Bruno | 2026-01-26 : aussi ligne 11 (14 h prévues au total) |
| 18 | 2026-02-17 · Copro. Résidence du Lac | equipe | Kevin | 2026-02-17 : aussi ligne 19 (14 h prévues au total) |
| 19 | 2026-02-17 · M. Hamon | equipe | Kevin | 2026-02-17 : aussi ligne 18 (14 h prévues au total) |
| 24 | 2026-03-02 · Mme Nguyen | equipe | Théo | 2026-03-02 : aussi ligne 25 (12 h prévues au total) |
| 25 | 2026-03-02 · SCI Les Tilleuls | equipe | Théo | 2026-03-02 : aussi ligne 24 (12 h prévues au total) |
| 28 | 2026-03-17 · Mme Pasquier | equipe | Kevin | 2026-03-17 : aussi ligne 29 (24 h prévues au total) |
| 29 | 2026-03-17 · M. Hamon | equipe | Kevin | 2026-03-17 : aussi ligne 28 (24 h prévues au total) |
| 47 | 2026-05-15 · M. Drouet | equipe | Théo | 2026-05-15 : aussi ligne 48 (16 h prévues au total) |
| 48 | 2026-05-15 · M. Rouxel | equipe | Théo | 2026-05-15 : aussi ligne 47 (16 h prévues au total) |
| 81 | 2026-08-18 · Copro. Résidence du Lac | equipe | Théo | 2026-08-18 : aussi ligne 83 (12 h prévues au total) |
| 83 | 2026-08-18 · SCI Les Tilleuls | equipe | Théo | 2026-08-18 : aussi ligne 81 (12 h prévues au total) |

### Export comptable

#### Avoir fournisseur au débit (attendu au crédit) (28)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 4 | FA2284 · Point P avoir | debit/credit | debit=3503.91 ; credit=None |
| 8 | FA7227 · KPRO avoir | debit/credit | debit=3932.08 ; credit=None |
| 15 | FA4977 · Point P avoir | debit/credit | debit=3771.19 ; credit=None |
| 27 | FA1440 · Leroy avoir | debit/credit | debit=5362.67 ; credit=None |
| 37 | FA9499 · Point P avoir | debit/credit | debit=2387.95 ; credit=None |
| 45 | FA9454 · MENUIZ OUEST avoir | debit/credit | debit=8374.91 ; credit=None |
| 53 | FA5873 · Point P avoir | debit/credit | debit=1618.95 ; credit=None |
| 63 | FA9115 · Point P avoir | debit/credit | debit=1580.42 ; credit=None |
| 68 | FA6744 · Point P avoir | debit/credit | debit=1952.11 ; credit=None |
| 70 | FA9720 · FENETRALU avoir | debit/credit | debit=7264.53 ; credit=None |
| 77 | FA1040 · KPRO avoir | debit/credit | debit=4135.89 ; credit=None |
| 81 | FA1752 · KPRO avoir | debit/credit | debit=8055.86 ; credit=None |
| 85 | FA1848 · Leroy avoir | debit/credit | debit=6007.42 ; credit=None |
| 86 | FA8032 · KPRO avoir | debit/credit | debit=6555.82 ; credit=None |
| 93 | FA8210 · FENETRALU avoir | debit/credit | debit=155.59 ; credit=None |
| 98 | FA5668 · KPRO avoir | debit/credit | debit=2293.65 ; credit=None |
| 109 | FA2083 · FENETRALU avoir | debit/credit | debit=2994.61 ; credit=None |
| 122 | FA5444 · KPRO avoir | debit/credit | debit=3793.01 ; credit=None |
| 127 | FA9083 · MENUIZ OUEST avoir | debit/credit | debit=4218.23 ; credit=None |
| 130 | FA2703 · MENUIZ OUEST avoir | debit/credit | debit=7653.13 ; credit=None |
| 132 | FA7102 · Leroy avoir | debit/credit | debit=8083.8 ; credit=None |
| 133 | FA7461 · KPRO avoir | debit/credit | debit=5260.47 ; credit=None |
| 156 | FA9614 · MENUIZ OUEST avoir | debit/credit | debit=3819.57 ; credit=None |
| 165 | FA4084 · Leroy avoir | debit/credit | debit=8532.22 ; credit=None |
| 168 | FA3137 · FENETRALU avoir | debit/credit | debit=3039.07 ; credit=None |
| 172 | FA8157 · Leroy avoir | debit/credit | debit=8784.68 ; credit=None |
| 207 | FA6343 · FENETRALU avoir | debit/credit | debit=856.28 ; credit=None |
| 210 | FA2641 · KPRO avoir | debit/credit | debit=5134.02 ; credit=None |

#### Banque : CB CARBURANT au débit (attendu au crédit) (5)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 67 | REL65 · CB CARBURANT | debit/credit | debit=2424.31 ; credit=None |
| 76 | REL74 · CB CARBURANT | debit/credit | debit=5731.96 ; credit=None |
| 110 | REL108 · CB CARBURANT | debit/credit | debit=6591.23 ; credit=None |
| 119 | REL117 · CB CARBURANT | debit/credit | debit=102.91 ; credit=None |
| 203 | REL201 · CB CARBURANT | debit/credit | debit=3601.65 ; credit=None |

#### Banque : FRAIS BANCAIRES au débit (attendu au crédit) (1)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 157 | REL155 · FRAIS BANCAIRES | debit/credit | debit=7170.03 ; credit=None |

#### Banque : LOYER ATELIER au débit (attendu au crédit) (3)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 66 | REL64 · LOYER ATELIER | debit/credit | debit=993.55 ; credit=None |
| 146 | REL144 · LOYER ATELIER | debit/credit | debit=7486.92 ; credit=None |
| 163 | REL161 · LOYER ATELIER | debit/credit | debit=8422.04 ; credit=None |

#### Banque : URSSAF au débit (attendu au crédit) (2)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 150 | REL148 · URSSAF | debit/credit | debit=8153.3 ; credit=None |
| 186 | REL184 · URSSAF | debit/credit | debit=8481.16 ; credit=None |

#### Banque : VIR CLIENT au crédit (attendu au débit) (3)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 33 | REL31 · VIR CLIENT ? | debit/credit | debit=None ; credit=6338.58 |
| 51 | REL49 · VIR CLIENT ? | debit/credit | debit=None ; credit=2420.19 |
| 220 | REL218 · VIR CLIENT ? | debit/credit | debit=None ; credit=7815.33 |

#### Débit et crédit remplis sur la même écriture (10)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 11 | REL9 · VIR CLIENT | debit/credit | debit=896.36 ; credit=896.36 |
| 48 | REL46 · VIR CLIENT | debit/credit | debit=6657.5 ; credit=6657.5 |
| 71 | REL69 · URSSAF | debit/credit | debit=1581.93 ; credit=1581.93 |
| 74 | REL72 · FRAIS BANCAIRES | debit/credit | debit=6425.64 ; credit=6425.64 |
| 82 | REL80 · LOYER ATELIER | debit/credit | debit=225.23 ; credit=225.23 |
| 100 | REL98 · LOYER ATELIER | debit/credit | debit=566.76 ; credit=566.76 |
| 113 | REL111 · URSSAF | debit/credit | debit=4693.63 ; credit=4693.63 |
| 169 | REL167 · URSSAF | debit/credit | debit=8275.52 ; credit=8275.52 |
| 181 | REL179 · VIR CLIENT | debit/credit | debit=6614.65 ; credit=6614.65 |
| 205 | REL203 · LOYER ATELIER | debit/credit | debit=8751.71 ; credit=8751.71 |

#### Libellé bancaire incertain (« ? ») (8)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 33 | REL31 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 51 | REL49 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 60 | REL58 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 162 | REL160 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 176 | REL174 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 182 | REL180 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 201 | REL199 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |
| 220 | REL218 · VIR CLIENT ? | EcritureLib | VIR CLIENT ? |

#### Écriture sans montant (9)

| Ligne | Repère | Champ | Valeur brute |
|---|---|---|---|
| 35 | REL33 · FRAIS BANCAIRES | debit/credit | debit=None ; credit=None |
| 89 | REL87 · VIR CLIENT | debit/credit | debit=None ; credit=None |
| 124 | REL122 · CB CARBURANT | debit/credit | debit=None ; credit=None |
| 135 | REL133 · VIR CLIENT | debit/credit | debit=None ; credit=None |
| 162 | REL160 · VIR CLIENT ? | debit/credit | debit=None ; credit=None |
| 173 | REL171 · FRAIS BANCAIRES | debit/credit | debit=None ; credit=None |
| 178 | REL176 · FRAIS BANCAIRES | debit/credit | debit=None ; credit=None |
| 182 | REL180 · VIR CLIENT ? | debit/credit | debit=None ; credit=None |
| 189 | REL187 · VIR CLIENT | debit/credit | debit=None ; credit=None |

### Référentiel

#### Accord marqué « données de démo » à remplacer (5)

| Ligne | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|
| 2 | note | DONNÉES DE DÉMO — à remplacer par les vrais accords de Bruno | K-Line |
| 3 | note | DONNÉES DE DÉMO — à remplacer par les vrais accords de Bruno | Deceuninck |
| 4 | note | DONNÉES DE DÉMO — à remplacer par les vrais accords de Bruno | Bubendorff |
| 5 | note | DONNÉES DE DÉMO — à remplacer par les vrais accords de Bruno | Somfy / Bubendorff |
| 6 | note | DONNÉES DE DÉMO — accord expiré, sert à montrer l'alerte hors accord | Millet Portes & Fenêtres |

#### Règle de majoration portant un taux de TVA (3)

| Ligne | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|
| 8 | taux_tva | 5,5% | MAJ-CHNT-DEPOSE-07 |
| 9 | taux_tva | 5,5% | MAJ-CHNT-ACCES-08 |
| 10 | taux_tva | 5,5% | MAJ-CHNT-CENTRE-09 |

### Onglet « tarifs perso »

#### Prix approximatif (« ~ ») (3)

| Ligne | Champ | Valeur brute | Valeur retenue |
|---|---|---|---|
| 7 | prix_vente_ht | ~2150 | 2150 |
| 8 | prix_vente_ht | ~495 | 495 |
| 9 | prix_vente_ht | ~380 | 380 |

## 6. Alias fournisseurs à rattacher

9 alias sur 9 ne sont rattachés à aucun fournisseur du référentiel. Pour les rattacher, remplir la colonne `fournisseur` de `data/manual/fournisseur_alias.csv` avec l'un de ces noms exacts : `Atelier Michel (Fabrication)`, `Bubendorff`, `Deceuninck`, `K-Line`, `Millet Portes & Fenêtres`, `Somfy / Bubendorff`. Laisser vide si le fournisseur n'est pas au référentiel (Leroy, Point P…), puis relancer le pipeline.

| Alias | Vu dans | Fournisseur rattaché |
|---|---|---|
| FENETRALU | compta |  |
| FenêtrAlu | tarifs_perso |  |
| KPRO | compta |  |
| Kpro (nouveau tarif?) | tarifs_perso |  |
| Leroy | compta |  |
| MENUIZ OUEST | compta |  |
| Menuiz'Ouest | tarifs_perso |  |
| Point P | compta |  |
| kpro | tarifs_perso |  |

## 7. Signaux métier (pour les axes alertes et tableau de bord)

Ce ne sont pas des erreurs de saisie, mais des faits utiles aux autres axes du projet.

- Devis à 5,5 % sans mention RGE (hors doublons) : **20**.
- Devis sans taux de TVA (hors doublons) : **20**.
- Poses avec heures réelles > prévues : **42**, dont **32** à +25 % ou plus.
- Poses sans devis pour le même client dans la même ville : **37** sur 109 (détail : table `anomalies`, source `poses`). Le lien pose → devis par client × ville n'est donc pas fiable.
- Écritures de vente (VE) : **85**, total au crédit **408 199,30 €** (HT ou TTC : non précisé dans l'export). Aucune facture ne cite de n° de devis : le rapprochement ne peut se faire que par client et montant.

## 8. Fichiers sources

Lus en lecture seule ; empreintes SHA-256 vérifiées identiques avant et après l'exécution.

| Fichier (sous data/raw) | SHA-256 |
|---|---|
| 3-Donnees-Ateliers-Michel-FICTIF/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/SUIVI DEVIS 2026 v3 FINAL (2).xlsx | afac9c0743b01080394c6ea2e4c4f6114d3d7ccc65c2946b6ac897469cf6cf6c |
| 3-Donnees-Ateliers-Michel-FICTIF/3-Donnees-Ateliers-Michel-FICTIF/01-Tableurs-de-Bruno/planning poses 2026.xlsx | 0a0756c99b1dead3327f1b45ac73a46a48cc3777b8856eec8d03873955ee7d78 |
| 3-Donnees-Ateliers-Michel-FICTIF/3-Donnees-Ateliers-Michel-FICTIF/02-Comptabilite/export_compta_2026_cabinet.csv | 51ed9d9f47dd99a4e39014267de1f3f1f499e950ab89b2edc16a7d07b94aec69 |
| 2-Referentiels-Ateliers-Michel.xlsx | ac4ed46450b1f815299cf61c82bd4186b4762535c182cd44008d39941692cc48 |
