# Contrats du groupe

Ce document fixe ce que chaque brique doit aux autres : où vit chaque donnée, comment le graphe est construit et ce que l'API renvoie au front. Une fois qu'il est validé, on le modifie seulement par une pull request sur ce fichier, approuvée par les personnes concernées.

Les données du sujet sont `2-Referentiels-Ateliers-Michel.xlsx` et le dossier `3-Donnees-Ateliers-Michel-FICTIF`.

Statut des sections :

| Section | Porteurs | Statut |
|---|---|---|
| 1. Frontière SQL / graphe | P1, P2 | à valider |
| 2. Modèle SQL | P1 | à valider |
| 3. Modèle du graphe | P2 (avec P3 pour le RAG) | à valider |
| 4. Contrat d'API | P4, Saran | à valider |
| 5. Décisions | tous | à trancher |

## 1. Frontière entre SQL et graphe (P1 + P2)

Les données qui bougent tous les jours et qu'on additionne vont en SQL. Celles qui décrivent le métier et que le RAG doit pouvoir citer vont dans le graphe.

| Donnée | Où | Source brute |
|---|---|---|
| Clients (nom, ville) | SQL | suivi des devis XLSX |
| Chantiers | SQL | suivi des devis, notes de chantier TXT |
| Devis et lignes de devis | SQL | suivi des devis XLSX, vieux devis PDF |
| Planning des poses | SQL | planning poses XLSX (heures prévues et réelles) |
| Factures fournisseurs et leurs lignes | SQL | factures scannées JPG (OCR) |
| Écritures comptables | SQL | export compta CSV (format FEC, latin-1) |
| Correspondance des références | SQL | onglet « tarifs perso » du suivi, factures |
| Anomalies de nettoyage | SQL | produit par les scripts de P1 |
| Produits | graphe | référentiel Excel, onglet `Grille_Tarifs_Fournisseurs` (14 produits), et onglet « tarifs perso » du suivi (8 produits de Bruno), en CSV propres fournis par P1 |
| Fournisseurs | graphe | référentiel Excel (6 noms) |
| Règles RGE, TVA et majorations | graphe | référentiel Excel, onglet `Regles_RGE_2026` (9 règles) |
| Accords fournisseurs | graphe | référentiel Excel, onglet `Accords_Fournisseurs` (5 accords) |
| Morceaux de texte pour le RAG | graphe (index vectoriel) | référentiels, notes, vieux devis |

Format des fichiers sources :

- Tous les fichiers (XLSX, CSV, TXT, PDF) commencent par une ligne bandeau « DONNÉES FICTIVES… » : la sauter au chargement.
- Notes de chantier : TXT en UTF-8, texte libre (une note est un mémo vocal transcrit).
- Export compta : CSV en latin-1, fins de ligne Windows, séparateur `;`, virgule décimale, dates `AAAAMMJJ`.
- Référentiel : les montants sont des textes (`"1 470,00 €"`), les temps aussi (`"2,5 h"`) : à convertir au chargement.
- Les références produits du référentiel ne sont pas régulières (pas de n° 11, `PVC-OSCILLO-015` à 3 chiffres) : les reprendre telles quelles.

Le référentiel et les fichiers de Bruno ne décrivent pas le même catalogue. Le référentiel liste 14 produits (`KL-FEN-ALU-01`…) chez K-Line, Deceuninck, Bubendorff, Somfy / Bubendorff, Millet et l'atelier lui-même. Le suivi, les vieux devis, les factures et le planning utilisent 8 produits (`FEN-PVC-2V`, `BAIE-ALU-240`…) chez FenêtrAlu, Kpro, Menuiz'Ouest, Point P et Leroy, avec des références écrites de plusieurs façons (`FENPVC2V`, `FEN BOIS 2V`, `PF PVC`). Les 8 produits de Bruno entrent aussi dans le graphe (voir §3), et la table `produits_alias` (§2) relie leurs différentes écritures à une seule réf. Le lien entre Kpro et K-Line n'est pas prouvé (le suivi note « accord Kpro ? ») : on ne le suppose pas.

Les deux bases se rejoignent par ces clés :

- `lignes_devis.produit_ref` (SQL) = `Produit.ref` (graphe), quand la ligne correspond à un produit du référentiel
- `produits_alias.produit_ref` (SQL) = `Produit.ref` (graphe)
- `clients.id` (SQL) = `Client.id` (graphe), si le nœud Client est retenu
- `lignes_devis.accord_id` (SQL) = `Accord.id` (graphe). Le référentiel ne donne pas d'identifiant d'accord : on le fabrique au chargement avec `ACC-` suivi du nom du fournisseur en majuscules, sans espaces ni ponctuation (`ACC-KLINE`, `ACC-DECEUNINCK`, `ACC-SOMFYBUBENDORFF`).

Pour les chiffres, c'est le SQL qui fait foi. Pour les prix catalogue, les remises et les règles, c'est le graphe.

## 2. Modèle SQL (P1)

Base : PostgreSQL (SQLite accepté en local). Noms en `snake_case`, montants en `NUMERIC(10,2)`, dates en `DATE` ou `TIMESTAMP`.

Quand une colonne est nettoyée à partir d'une valeur brute (statut, TVA, date, montant, nom du client, numéro de devis), on garde aussi la valeur brute dans une colonne `<nom>_source` en TEXT (ex. `statut_source = "relancé 2x"`). Les tableaux ci-dessous ne répètent pas ces colonnes.

### `clients`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | ex. `CLI-001`, fabriqué au chargement |
| nom | TEXT | normalisé (`MME PASQUIER` → `Mme Pasquier`) |
| type | TEXT | `particulier`, `copropriete`, `sci` ou `collectivite` |
| ville | TEXT | |
| adresse, code_postal | TEXT | nullable ; absents des données |
| telephone, email | TEXT | nullable ; absents des données |

### `chantiers`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | ex. `CHA-001` |
| client_id | TEXT FK → clients | |
| ville | TEXT | le suivi ne donne que la ville |
| type_logement | TEXT | nullable ; `maison`, `appartement`, `immeuble` ou `local_commercial` |
| annee_construction | INTEGER | nullable ; présente seulement dans certaines notes (« maison 1978 ») |
| logement_plus_2_ans | BOOLEAN | nullable ; c'est ce que testent les règles TVA ; si inconnu, l'agent le signale dans `points_a_verifier` |
| depose_totale | BOOLEAN | règle `MAJ-CHNT-DEPOSE-07` (+25 % de temps de pose) |
| etage_sans_ascenseur | BOOLEAN | règle `MAJ-CHNT-ACCES-08` (+15 %) ; « 3e étage sans asc. » revient souvent dans le suivi |
| hyper_centre_abf | BOOLEAN | règle `MAJ-CHNT-CENTRE-09` (+10 %) |
| notes_brutes | TEXT | texte des notes de chantier |
| date_visite | DATE | nullable |

### `devis`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | normalisé au format `D2026-001` |
| numero_origine | TEXT | numéro tel qu'écrit par Bruno (`D2`, `2026/7`, `DV90`…) |
| chantier_id | TEXT FK → chantiers | |
| statut | TEXT | `brouillon`, `a_valider`, `envoye`, `signe`, `refuse` ou `inconnu` (statut vide dans le suivi) |
| date_creation | DATE | |
| date_envoi | DATE | nullable ; remplie quand le devis passe à `envoye` ; pour l'historique, = date du devis (le suivi n'a pas de date d'envoi) ; sert à l'alerte « sans réponse » |
| date_reponse | DATE | nullable |
| nb_relances | INTEGER | nullable ; colonne « relance » du suivi |
| taux_tva | NUMERIC(4,2) | nullable ; le suivi donne un seul taux par devis |
| total_ht, total_tva, total_ttc | NUMERIC(10,2) | calculés par le code, jamais par le LLM |
| remarque | TEXT | nullable ; colonne « remarque » du suivi |
| genere_par_ia | BOOLEAN | pour mesurer le gain |
| valide_par | TEXT | nullable ; qui a validé |
| duree_preparation_min | INTEGER | nullable ; pour chronométrer le gain |

Reprise du suivi des devis (`SUIVI DEVIS 2026 v3 FINAL (2).xlsx`, onglet `suivi devis 2026 (vrai)`, 101 lignes) :

- Colonnes sources : `N°`, `date`, `client`, `ville`, `objet`, `montant`, `TVA?`, `statut`, `relance`, `remarque`.
- Statuts :
  - `signé`, `SIGNE` → `signe` ; `ok` → `signe` (à confirmer, ambigu)
  - `envoyé`, `relancé 2x`, `en attente` → `envoye`
  - `perdu` → `refuse`
  - `à refaire` → `brouillon`
  - vide → `inconnu`
- TVA : `5,5 RGE`, `5,5`, `5.5%` → 5.5 ; `10`, `10%` → 10 ; `20` → 20 ; `?` et vide → nul.
- Relance : `2` → 2 ; `oui`, `x` → 1 ; vide → nul.
- Dates en plusieurs formats (`28/11`, `17-10-26`, `17/02/2026`, date Excel), parfois sans année : 2026 par défaut.
- `montant` ne dit pas s'il est HT ou TTC. Il correspond à la somme des prix de vente des produits : on le prend comme HT hors pose (hypothèse).
- `objet` liste les produits sans les quantités : pas de lignes de devis pour ces devis, seulement le total.
- Doublons : supprimer les 3 lignes marquées `DOUBLON`, garder et signaler les lignes marquées `doublon ?`.

### `lignes_devis`

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| devis_id | TEXT FK → devis | |
| type_ligne | TEXT | `produit` ou `pose` |
| produit_ref | TEXT | nullable ; = `Produit.ref` du graphe ; nul pour la pose ou une désignation non reconnue |
| designation | TEXT | |
| quantite | NUMERIC(10,3) | 3 décimales pour les heures de pose (5,625 h) |
| unite | TEXT | `u` (toutes les données sont à l'unité) ; `h` pour une ligne de pose |
| prix_unitaire_ht | NUMERIC(10,2) | |
| remise_pct | NUMERIC(5,2) | 0 par défaut ; usage selon la décision du §5 |
| accord_id | TEXT | nullable ; = `Accord.id` du graphe |
| taux_tva | NUMERIC(4,2) | 5.5, 10 ou 20 |
| total_ht | NUMERIC(10,2) | |

Les vieux devis PDF ont une ligne « Pose et dépose » (780 € ou 1 200 €), parfois « Pose incluse ? » sans montant : elle devient une ligne `pose`. Les numéros et clients de ces PDF ne correspondent pas toujours au nom du fichier ni au suivi : P1 le signale au lieu de corriger.

### `produits_alias`

| Colonne | Type | Note |
|---|---|---|
| alias | TEXT PK | référence ou désignation telle qu'écrite (`FEN-PVC-2V`, `FENPVC2V`, `Fenêtre PVC 2 vantaux`) |
| source | TEXT | `tarifs_perso`, `facture`, `suivi`, `devis_pdf` |
| produit_ref | TEXT | = `Produit.ref` du graphe : la réf de Bruno (`FEN-PVC-2V`…) pour ses produits |
| prix_achat_ht, prix_vente_ht | NUMERIC(10,2) | nullable ; prix de l'onglet « tarifs perso » |

### `poses`

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| semaine | INTEGER | `S2` → 2 |
| jour | TEXT | normalisé (`lun`, `lundi` → `lundi`) |
| equipe | TEXT | ex. `Kevin + Théo`, `intérim` |
| client_id | TEXT FK → clients | |
| ville | TEXT | colonne « adresse » du planning, qui ne contient que la ville |
| ouvrage | TEXT | désignation, à relier par `produits_alias` |
| heures_prevues | NUMERIC(5,2) | |
| heures_reelles | NUMERIC(5,2) | nullable |
| note | TEXT | nullable |

Sert à une alerte bonus « heures dépassées » (heures réelles au-dessus des heures prévues).

### `factures` (fournisseurs)

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | numéro lu sur la facture (`FA4288`, `F-1123`) ; = `ecritures_compta.piece_ref` |
| fournisseur | TEXT | nom tel que lu (`KPRO Menuiseries`, `MENUIZ'OUEST`…) |
| date_facture | DATE | |
| montant_ht, montant_tva, montant_ttc | NUMERIC(10,2) | |
| taux_tva | NUMERIC(4,2) | 20 sur toutes les factures vues |
| fichier_source | TEXT | nom du JPG |
| confiance_ocr | NUMERIC(3,2) | entre 0 et 1 ; sous 0.8, à vérifier à la main |

### `lignes_facture`

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| facture_id | TEXT FK → factures | |
| ref_fournisseur | TEXT | telle que lue (`FENPVC2V`, `BAIE ALU 240`) |
| designation | TEXT | |
| quantite | NUMERIC(10,2) | |
| prix_unitaire_ht | NUMERIC(10,2) | |

### `ecritures_compta`

Colonnes sources : `JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit`.

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| journal | TEXT | `VE` (ventes), `AC` (achats), `BQ` (banque) |
| date_ecriture | DATE | |
| compte | TEXT | `706000`, `607000`, `512000` |
| compte_lib | TEXT | |
| piece_ref | TEXT | numéro de facture client (`F2026-001`), fournisseur (`FA2284`) ou relevé (`REL5`) |
| libelle | TEXT | |
| debit, credit | NUMERIC(10,2) | |
| devis_id | TEXT | nullable ; la compta ne connaît pas les devis : rapprochement seulement par client (dans le libellé) et montant |

### `anomalies`

Une ligne par valeur qu'on n'a pas pu nettoyer ou qu'on a corrigée par hypothèse.

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| fichier_source | TEXT | ex. `SUIVI DEVIS 2026 v3 FINAL (2).xlsx` |
| ligne_source | INTEGER | numéro de ligne dans le fichier |
| table_cible | TEXT | ex. `devis` |
| id_cible | TEXT | nullable ; ex. `D2026-034` |
| champ | TEXT | ex. `taux_tva` |
| valeur_brute | TEXT | |
| probleme | TEXT | ex. `TVA inconnue (?)`, `doublon`, `date sans année` |
| action | TEXT | `ignoree`, `corrigee`, `a_verifier` |

P1 résume cette table dans le README. Déjà repérés : statuts vides, TVA `?`, doublons, dates sans année ; en compta, des écritures de banque avec le même montant au débit et au crédit, des « avoirs » fournisseurs passés au débit comme des achats, et des « VIR CLIENT ? » sans client.

## 3. Modèle du graphe (P2, avec P3 pour le RAG)

### Nœuds

| Label | Propriétés principales |
|---|---|
| `Produit` | `ref` (clé, = `Ref_Produit`), `nom` (= `Designation`), `categorie` (= `Categorie` : Fenêtres Alu, Fenêtres PVC, Fenêtres Bois, Baies Vitrées, Portes d'entrée, Volets Roulants, Agencement sur mesure, et `Volets Battants` pour un produit de Bruno), `dimensions_standard`, `prix_achat_ht`, `coef_marge`, `prix_vente_ht`, `temps_pose_h`, `taux_horaire_pose_ht`, `coef_thermique` (= `Coef_Uw_Thermique` : Uw pour fenêtres et baies, Ud pour portes, Delta R pour volets, vide pour l'agencement), `source` (= `Source_Catalogue`), `catalogue` (`referentiel` ou `bruno`). Les produits `bruno` n'ont que `ref`, `nom`, `prix_achat_ht`, `prix_vente_ht`, `categorie` et leur fournisseur (FenêtrAlu, Kpro, Menuiz'Ouest) ; le reste est vide. L'éligibilité RGE est calculée par le code à partir des règles, elle n'est pas stockée. |
| `Fournisseur` | `id` (clé, fabriqué : `KLINE`, `DECEUNINCK`…), `nom` |
| `Regle` | `id` (clé, = `Code_Regle`, ex. `RGE-FEN-01`), `type` (`RGE`, `TVA` ou `MAJORATION`), `libelle` (= `Categorie_Regle`), `condition` (= `Condition_Declenchement`, texte lisible), `seuil` (= `Seuil_Technique_Uw`), `taux_tva`, `majoration_pct`, `mention_obligatoire` (= `Mention_Obligatoire_Devis`), `source` (= `Source_Reglementaire`), `age_min_logement` (en années, ex. `2`) et `travaux_energetiques` (`true` ou `false`), ces deux derniers remplis par P2 à partir de la condition. Le code compare `age_min_logement`, `travaux_energetiques` et `seuil` au chantier et au produit ; `condition` sert seulement à l'affichage et au RAG. |
| `Accord` | `id` (clé, fabriqué : `ACC-KLINE`), `actif` (= `Accord_Actif`), `remise_pct` (= `Remise_Negociee_Pct`), `date_fin` (= `Date_Fin_Accord`), `note`. Pas de date de début ni de conditions dans les données. (Si l'option nœud est retenue, voir §5.) |
| `Client` | `id` (= `clients.id` SQL), `nom` (optionnel, à confirmer par P1 et P2) |
| `Chunk` | `id`, `texte`, `source` (fichier et page ou ligne), `embedding` (pour le RAG ; optionnel si l'index vectoriel est abandonné, voir §6) |
| `Categorie` | `label` (ex. `Fenêtres PVC`). Une par valeur de `Produit.categorie` ; les produits `bruno` reçoivent aussi une catégorie (dont `Volets Battants` pour `VB-BOIS`) pour qu'on puisse calculer leur TVA. |
| `TauxTVA` | `taux` (`5.5`, `10` ou `20`), `label`. Trois nœuds. |

Particularités du référentiel :
- Les 9 règles se répartissent en 4 `RGE` (fenêtres, baies, portes, volets), 2 `TVA` (10 % rénovation, 20 % neuf et agencement) et 3 `MAJORATION` (dépose totale, étage sans ascenseur, hyper-centre).
- Seuils limites : le volet solaire `VR-SOLAIRE-BUB-08` a Delta R = 0,22 alors que la règle `RGE-VOLET-04` demande > 0,22. Le facteur Sw demandé par `RGE-FEN-01` n'est pas dans le référentiel : l'agent le met dans `points_a_verifier`.
- Les 5 accords sont des données de démo. Celui de Millet est expiré (30/06/2026) et sert à montrer l'alerte « hors accord » sur `BOIS-FEN-MELEZE-13`.

### Relations

| Relation | Sens |
|---|---|
| `FOURNIT` | `(Fournisseur)-[:FOURNIT]->(Produit)` |
| `ACCORDE` | `(Fournisseur)-[:ACCORDE]->(Accord)` ; un accord couvre tous les produits du fournisseur |
| `S_APPLIQUE_A` | `(Regle)-[:S_APPLIQUE_A]->(Produit)` |
| `DECRIT` | `(Chunk)-[:DECRIT]->(Produit | Regle | Accord)`, pour que le RAG cite un nœud précis |
| `EQUIVALENT_A` | `(Produit {catalogue: "bruno"})-[:EQUIVALENT_A]->(Produit {catalogue: "referentiel"})`, seulement quand l'équivalent est évident |
| `A_ACHETE` | `(Client)-[:A_ACHETE]->(Produit)`, optionnelle |
| `EST_UN` | `(Produit)-[:EST_UN]->(Categorie)` |
| `PEUT_BENEFICIER_DE` | `(Categorie)-[:PEUT_BENEFICIER_DE]->(Regle {type: "RGE"})` : la règle RGE possible pour cette catégorie, si le seuil est respecté |
| `SINON` | `(Categorie)-[:SINON]->(Regle {id: "TVA-RENO-STD-05"})` : la règle de repli à 10 % quand le seuil RGE n'est pas respecté |
| `SOUMISE_A` | `(Categorie)-[:SOUMISE_A]->(Regle {id: "TVA-NEUF-AGENC-06"})` : catégories d'agencement, toujours à 20 % |
| `DONNE_TAUX` | `(Regle)-[:DONNE_TAUX]->(TauxTVA)`, pour les règles `RGE` et `TVA` seulement |

`S_APPLIQUE_A` est déduite des liens par catégorie : pour chaque produit, une relation vers chaque règle liée à sa catégorie. Les relations par catégorie servent au calcul de la TVA (ordre du §4) ; `S_APPLIQUE_A` sert aux requêtes directes et au RAG.

### Requêtes que P2 fournit à P3 et P4

Le graphe doit savoir répondre à ces cinq questions :

1. Prix de vente, temps de pose et fournisseur d'un produit, avec l'accord du fournisseur s'il est actif à une date donnée.
2. Taux de TVA applicable à un produit pour un chantier donné (logement de plus de 2 ans, seuil thermique…), avec la règle et sa mention obligatoire.
3. Majorations de temps de pose applicables à un chantier (dépose totale, étage, hyper-centre), avec les règles citées.
4. Accords qui expirent dans les N jours, et accords inactifs.
5. Les `Chunk` les plus proches d'une question (index vectoriel), avec leur nœud décrit.

## 4. Contrat d'API (P4 + Saran)

### Conventions

- Base : `/api`. JSON en entrée et en sortie, UTF-8, clés en `snake_case`.
- Montants : en euros, toujours précisés HT ou TTC dans le nom du champ (`total_ht`). Format selon la décision du §5 ; les exemples ci-dessous suivent la recommandation (chaînes décimales).
- Dates : ISO 8601 (`2026-12-14`).
- CORS : P4 autorise l'URL du front (en local et en ligne) dans la configuration CORS de l'API.
- Erreurs : code HTTP adapté et corps unique :

```json
{ "erreur": { "code": "DEVIS_INTROUVABLE", "message": "Le devis D2026-999 n'existe pas." } }
```

  Codes : `DEVIS_INTROUVABLE` (404), `ENTREE_INVALIDE` (422, entrée qui ne respecte pas le format),
  `ROUTE_INTROUVABLE` (404), `BASE_INDISPONIBLE` (503, base non générée), `LLM_DELAI_DEPASSE` (504, voir `POST /api/pre-devis`),
  `LLM_NON_CONFIGURE` (503, clé du LLM absente ou refusée), `LLM_ERREUR` (502, autre erreur du LLM),
  `DEVIS_DEJA_TRAITE` (409, validation d'un devis qui n'est pas `a_valider`).

- Le front ne calcule aucun montant : il affiche ce que l'API renvoie.
- Données manquantes : pour les devis repris du suivi, `lignes` est vide. `total_ht`, `total_tva` et `total_ttc` peuvent être `null` si l'info manque (TVA inconnue pour 20 devis). Dans une ligne, `quantite`, `unite`, `prix_unitaire_ht`, `taux_tva` et `total_ht` peuvent être `null`. `taux_signature` est `null` si aucun devis n'est signé ni refusé.
- Aucun prix ne part au client sans passer par `POST /api/devis/{id}/validation`.

### Routes

| Méthode | Route | Rôle | Fonctionnalité |
|---|---|---|---|
| GET | `/api/sante` | vérifier que l'API, la base, le graphe et le LLM répondent | déploiement |
| GET | `/api/tableau-de-bord` | indicateurs | 3 |
| GET | `/api/devis` | liste des devis (filtre `?statut=`) | 3 |
| GET | `/api/devis/{id}` | détail d'un devis | 1, 3 |
| POST | `/api/pre-devis` | notes de chantier → pré-devis chiffré | 1 |
| POST | `/api/devis/{id}/validation` | Bruno valide, corrige ou rejette | 1 |
| POST | `/api/questions` | question au référentiel, réponse sourcée | 2 |
| GET | `/api/alertes` | accords qui expirent ou inactifs, devis sans réponse | 4 |
| GET | `/api/brief` | brief du matin (bonus) | 5 |

### GET /api/tableau-de-bord

Paramètre optionnel : `?annee=2026`.

```json
{
  "periode": "2026",
  "nb_devis": 98,
  "par_statut": { "brouillon": 6, "a_valider": 0, "envoye": 30, "signe": 30, "refuse": 7, "inconnu": 25 },
  "taux_signature": "0.81",
  "ca_signe_ht": "214350.00",
  "ca_prevu_ht": "236400.00",
  "derniers_devis": [
    { "id": "D2026-001", "client": "Mme Pasquier", "statut": "signe", "total_ht": "7920.00", "date_envoi": "2026-11-28" }
  ]
}
```

Définitions à respecter par P1 et P4 :
- `taux_signature` = signés / (signés + refusés), hors devis encore en attente.
- `ca_prevu_ht` = somme des `total_ht` des devis `envoye`, non pondérée.
- `inconnu` = devis dont le statut est vide dans le suivi.
- Les montants du suivi sont pris comme HT (voir §2).

### GET /api/devis et GET /api/devis/{id}

`GET /api/devis` (filtre optionnel `?statut=envoye`), du plus récent au plus ancien :

```json
[
  { "id": "D2026-001", "client": "Mme Pasquier", "statut": "signe", "total_ht": "7920.00", "date_envoi": "2026-11-28" }
]
```

Même format que `derniers_devis` du tableau de bord. `GET /api/devis/{id}` renvoie le devis complet, au même format que la sortie de `POST /api/pre-devis` ; `404 DEVIS_INTROUVABLE` s'il n'existe pas.

### POST /api/pre-devis

Entrée :

```json
{
  "notes": "visite Gaudin 14/10. salon : baie 240 alu RAL 7016 remplace ancienne bois, dépose ok. cuisine fenetre 2v pvc blanc 115x125 env. maison 1978 -> tva réduite normalement...",
  "client_id": "CLI-007",
  "chantier_id": null
}
```

`client_id` et `chantier_id` sont optionnels : si absents, l'agent les déduit des notes et les signale dans `points_a_verifier`.

Sortie (`201`) :

```json
{
  "id": "D2026-096",
  "statut": "a_valider",
  "client": { "id": "CLI-007", "nom": "M. et Mme Gaudin" },
  "chantier": { "id": "CHA-031", "ville": "Beaucouzé", "annee_construction": 1978, "logement_plus_2_ans": true, "depose_totale": true },
  "lignes": [
    {
      "id": 1,
      "type_ligne": "produit",
      "produit_ref": "PVC-FEN-CONF-04",
      "designation": "Fenêtre PVC 2 vantaux profil Elegant ThermoFibra",
      "quantite": "1",
      "unite": "u",
      "prix_unitaire_ht": "435.00",
      "remise_pct": "0.00",
      "accord_id": "ACC-DECEUNINCK",
      "taux_tva": "5.5",
      "total_ht": "435.00"
    },
    {
      "id": 2,
      "type_ligne": "pose",
      "produit_ref": null,
      "designation": "Pose fenêtre PVC, dépose totale (+25 %)",
      "quantite": "2.5",
      "unite": "h",
      "prix_unitaire_ht": "55.00",
      "remise_pct": "0.00",
      "accord_id": null,
      "taux_tva": "5.5",
      "total_ht": "137.50"
    }
  ],
  "totaux": { "total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99" },
  "regles_appliquees": [
    { "id": "RGE-FEN-01", "libelle": "Eligibilité RGE Fenêtres", "source": "CGI Art. 278-0 bis A / CITE-MaPrimeRénov 2026" },
    { "id": "MAJ-CHNT-DEPOSE-07", "libelle": "Majoration Dépose Totale", "source": "DTU 36.5 Mise en œuvre des fenêtres" }
  ],
  "mentions_obligatoires": [
    "Fourniture et pose de fenêtres certifiées RGE - Uw <= 1.3 W/m²K, Sw >= 0.3 - TVA 5,5% art. 278-0 bis A du CGI",
    "Dépose complète de l'ancien dormant y compris raccords d'étanchéité et finitions périphériques (+25% temps MO)"
  ],
  "points_a_verifier": [
    "Facteur Sw de la fenêtre absent du référentiel : condition RGE à confirmer.",
    "Baie alu 240 : pas de produit équivalent sûr dans le référentiel, non chiffrée."
  ],
  "duree_ms": 18400
}
```

Contraintes :
- Le LLM structure les notes (produits, quantités, dimensions, état du chantier) ; le code calcule les prix, remises, TVA, majorations et totaux à partir du graphe.
- La ligne de pose = `temps_pose_h` × quantité × (1 + somme des majorations), au `taux_horaire_pose_ht` du produit.
- Ordre de choix de la TVA, ligne par ligne :
  1. local commercial, logement de moins de 2 ans ou produit d'agencement : 20 % (`TVA-NEUF-AGENC-06`) ;
  2. sinon, une règle `RGE-…` reliée au produit dont le seuil est respecté : 5,5 % ;
  3. sinon : 10 % (`TVA-RENO-STD-05`).
  - Âge du logement inconnu : on calcule avec l'hypothèse « plus de 2 ans » et on l'écrit dans `points_a_verifier`.
  - La ligne de pose prend la TVA du produit qu'elle pose.
  - Le taux de 5,5 % écrit sur les règles `MAJ-CHNT-*` dans le référentiel est ignoré : ces règles ne changent que le temps de pose.
- Remise d'accord : elle s'applique au prix d'achat de Bruno (voir §5). Côté client, `remise_pct` reste à `"0.00"` sauf geste commercial ; `accord_id` indique l'accord utilisé pour la marge.
- Les mentions obligatoires viennent de `Regle.mention_obligatoire` des règles appliquées, sans reformulation.
- Quand l'agent ne peut pas déterminer une valeur, il la signale dans `points_a_verifier` au lieu de l'inventer.
- Délai : réponse en moins de 60 s ; le front affiche un indicateur d'attente. Au-delà : `504` avec code `LLM_DELAI_DEPASSE`.

### POST /api/devis/{id}/validation

Entrée :

```json
{
  "decision": "valide",
  "lignes": [ { "id": 1, "quantite": "2" } ],
  "valide_par": "Bruno",
  "duree_validation_ms": 100000
}
```

- `decision` : `valide` ou `rejete`.
- `lignes` : optionnel ; seules les lignes corrigées. L'API recalcule les totaux.
- Une ligne corrigée est désignée par son `id` (champ `id` des lignes du devis). `produit_ref` seul reste accepté, mais deux lignes du même produit ne se distinguent alors pas.
- `duree_validation_ms` : optionnel ; temps de relecture de Bruno mesuré par le front (ouverture du devis → décision), enregistré avec le devis pour prouver le gain (§7).
- Validé : l'API recalcule chaque ligne corrigée et les totaux (TVA arrondie une fois par taux, comme l'agent). Quand la quantité d'un produit change, la ligne de pose qui le suit est ajustée en proportion, sauf si elle est elle-même corrigée. Rejeté : les corrections sont ignorées.
- Sortie : le devis complet, au même format que `POST /api/pre-devis`, avec `statut` à `envoye` (validé) ou `refuse` (rejeté).
- Erreurs : `404 DEVIS_INTROUVABLE` ; `409 DEVIS_DEJA_TRAITE` si le devis n'est pas `a_valider` ; `422 ENTREE_INVALIDE` si une ligne corrigée n'est pas dans le devis, ou si son `produit_ref` figure sur plusieurs lignes.

### POST /api/questions

Entrée :

```json
{ "question": "Quelle TVA pour des fenêtres dans une maison de 1978 ?" }
```

Sortie :

```json
{
  "reponse": "La TVA est de 5,5 % si les fenêtres ont un Uw inférieur ou égal à 1,30 W/m²K et un Sw d'au moins 0,3, car le logement a plus de 2 ans. Sinon, c'est 10 %.",
  "sources": [
    { "type": "regle", "id": "RGE-FEN-01", "libelle": "Eligibilité RGE Fenêtres", "extrait": "Remplacement fenêtres ou portes-fenêtres dans logement > 2 ans avec Uw <= 1.30 W/m²K et Sw >= 0.3" },
    { "type": "regle", "id": "TVA-RENO-STD-05", "libelle": "TVA Rénovation Non-RGE", "extrait": "…" }
  ],
  "trouve": true
}
```

- `type` de source : `regle`, `produit`, `accord`, `fournisseur`, `document`.
- Champs d'une source : `type`, `id`, `libelle`, `extrait`, plus deux champs optionnels pour les sources de type `document` (note de chantier, vieux devis) : `fichier` (ex. `devis_Pasquier_3.pdf`) et `page_ou_ligne` (ex. `"p. 1"` ou `"ligne 12"`).
- Si rien de pertinent n'est trouvé : `trouve: false`, `sources: []` et une réponse qui dit que l'information n'a pas été trouvée. L'API ne répond jamais sans source.

### GET /api/alertes

```json
[
  {
    "id": "ALR-ACC-KLINE",
    "type": "accord_expire",
    "niveau": "attention",
    "message": "L'accord ACC-KLINE avec K-Line expire le 31/12/2026.",
    "cible": { "type": "accord", "id": "ACC-KLINE" },
    "date_echeance": "2026-12-31"
  },
  {
    "id": "ALR-HA-BOIS-FEN-MELEZE-13",
    "type": "hors_accord",
    "niveau": "attention",
    "message": "Le produit BOIS-FEN-MELEZE-13 vient de Millet Portes & Fenêtres, dont l'accord a expiré le 30/06/2026.",
    "cible": { "type": "accord", "id": "ACC-MILLETPORTESFENETRES" },
    "date_echeance": "2026-06-30"
  },
  {
    "id": "ALR-D2026-018",
    "type": "devis_sans_reponse",
    "niveau": "info",
    "message": "Devis D2026-018 envoyé il y a 21 jours sans réponse.",
    "cible": { "type": "devis", "id": "D2026-018" },
    "date_echeance": null,
    "date_envoi": "2026-10-20"
  }
]
```

- `type` : `accord_expire`, `hors_accord` ou `devis_sans_reponse`.
- `date_envoi` : seulement pour `devis_sans_reponse` (date d'envoi du devis) ; absent ou `null` sinon.
- `niveau` : `info`, `attention`, `urgent`.
- Seuils proposés : accord qui expire dans 30 jours (urgent sous 7 jours) ; devis `envoye` sans réponse depuis 15 jours ; `hors_accord` quand un produit vient d'un fournisseur dont l'accord est inactif.
- Les 4 accords actifs finissent le 31/12/2026 : ils remontent tous pendant la semaine de démo.

### GET /api/brief (bonus)

```json
{
  "date": "2026-12-18",
  "texte": "Bonjour Bruno. 4 accords expirent le 31/12, 3 devis à valider…",
  "alertes": [],
  "devis_a_valider": []
}
```

- `texte` : écrit par l'API à partir des vraies données (devis à valider, accords qui expirent, produits hors accord, devis à relancer), sans LLM.
- `alertes` : seulement les alertes `urgent` et `attention` du jour, au format de `GET /api/alertes`.
- `devis_a_valider` : les devis au statut `a_valider`, au format de `GET /api/devis`.

### Travail en parallèle

P4 publie des réponses fictives conformes à ce contrat (routes qui renvoient les exemples ci-dessus). Saran branche le front dessus, et P4 remplace les fausses réponses par les vraies sans que le front change.

## 5. Décisions à trancher lundi

La colonne « Décision » se remplit en réunion.

| Sujet | Options | Recommandation | Concerne | Décision |
|---|---|---|---|---|
| Accord fournisseur dans le graphe | nœud `Accord` ou relation `PROPOSE` entre fournisseur et produit | Nœud. Un accord a une date de fin, une remise et un état actif ou non, fait l'objet d'alertes et doit pouvoir être cité par le RAG avec un identifiant. | P2, P3 | |
| À quoi sert la remise d'accord | baisse le prix d'achat de Bruno, ou baisse le prix vendu au client | Prix d'achat : c'est une remise négociée avec le fournisseur. Le prix client reste `prix_vente_ht` et la remise sert à calculer la marge. L'exemple du pré-devis suit cette option (`remise_pct` à `"0.00"` côté client). Avis P3 : d'accord. | P2, P3, P4 | |
| Produits de Bruno face au référentiel | mettre les 8 produits de Bruno dans le graphe, ou seulement une table de correspondance vers les 14 du référentiel | Les mettre dans le graphe (`catalogue: "bruno"`), pour que chaque `produit_ref` des devis existe dans le graphe sans forcer d'équivalence. Ajouter `EQUIVALENT_A` seulement quand c'est évident (même type, même matériau). Les nouveaux pré-devis utilisent le référentiel. | P1, P2 | |
| Format des montants | nombres ou chaînes décimales | Chaînes décimales (`"572.50"`), pour éviter les erreurs d'arrondi des flottants entre Python, JSON et JavaScript. Le back calcule tous les totaux en `Decimal`, le front ne fait qu'afficher. | P1, P4, Saran | |
| Fournisseur du LLM | Claude ou celui de l'école | Claude par défaut, derrière une seule fonction d'appel choisie par variable d'environnement (`LLM_PROVIDER`). Si l'école fournit un modèle, il suffit de changer la variable. | P3, P4 | |
| Base graphe | Neo4j ou une alternative | Neo4j (AuraDB Free pour la mise en ligne) : l'index vectoriel intégré évite une deuxième base pour le RAG. | P2, P3 | |

## 6. Variables d'environnement

Documentées dans `.env.example`, jamais commitées avec des valeurs réelles.

| Variable | Utilisée par |
|---|---|
| `DATABASE_URL` | API et `python -m src.ingest.vers_postgres` (PostgreSQL Supabase, adresse « Session pooler » ; vide = SQLite) |
| `DB_PATH` | API (chemin de la base SQLite de P1 ; vide = `data/clean/ateliers_michel.db`) |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | API, scripts de chargement du graphe |
| `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` | IA |
| `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` (seulement si le service d'embeddings est externe) | IA (RAG) |
| `VITE_API_BASE_URL` | front |
| `CORS_ORIGINS` | API (URL du front autorisées, séparées par des virgules) |

Claude ne fournit pas d'embeddings : il faut un modèle à part, défini par `EMBEDDING_MODEL`. Autre option, vu la petite taille du corpus (9 règles, 14 produits, 5 accords, 4 notes, 5 devis) : se passer de l'index vectoriel. Choix tranché par P3 dans le ticket #45.

## 7. Jalons

| Date | Jalon | Responsable |
|---|---|---|
| Lun. 14 déc. | Contrats figés (ce document), réponses fictives de l'API en ligne | tous ; P4 pour les réponses fictives |
| Mar. 15 et mer. 16 déc. | Chacun avance sur sa brique ; point de 10 min chaque matin | tous |
| Jeu. 17 déc. soir | Tout branché de bout en bout sur l'URL en ligne | Saran vérifie |
| Ven. 18 déc. | Démo, vidéo de 10 min, README (architecture, limites) rendus | Saran, avec tous |

Règle de preuve pour la démo et le README : chaque gain annoncé est chronométré (75 min par devis à la main contre `duree_ms` + temps de validation), chaque test peut être rejoué, et chaque limite connue est écrite.
