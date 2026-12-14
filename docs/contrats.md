# Contrats du groupe

Ce document fixe ce que chaque brique doit aux autres : où vit chaque donnée, comment le graphe est construit et ce que l'API renvoie au front. Une fois qu'il est validé, on le modifie seulement par une pull request sur ce fichier, approuvée par les personnes concernées.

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
| Clients (identité, adresse) | SQL | suivi des devis XLSX |
| Chantiers | SQL | suivi des devis, notes de chantier TXT |
| Devis et lignes de devis | SQL | suivi des devis XLSX, vieux devis PDF |
| Factures | SQL | factures scannées JPG (OCR) |
| Écritures comptables | SQL | export compta CSV (latin-1) |
| Produits | graphe | référentiel Excel (14 produits) |
| Fournisseurs | graphe | référentiel Excel |
| Règles RGE et TVA | graphe | référentiel Excel (9 règles) |
| Accords fournisseurs | graphe | référentiel Excel (5 accords) |
| Morceaux de texte pour le RAG | graphe (index vectoriel) | référentiels, notes, vieux devis |

Les deux bases se rejoignent par ces clés :

- `lignes_devis.produit_ref` (SQL) = `Produit.ref` (graphe)
- `clients.id` (SQL) = `Client.id` (graphe), si le nœud Client est retenu
- `lignes_devis.accord_id` (SQL) = `Accord.id` (graphe)

Pour les chiffres, c'est le SQL qui fait foi. Pour les prix catalogue, les remises et les règles, c'est le graphe.

## 2. Modèle SQL (P1)

Base : PostgreSQL (SQLite accepté en local). Noms en `snake_case`, montants en `NUMERIC(10,2)`, dates en `DATE` ou `TIMESTAMP`.

### `clients`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | ex. `CLI-001` |
| nom | TEXT | |
| type | TEXT | `particulier` ou `professionnel` |
| adresse, code_postal, ville | TEXT | |
| telephone, email | TEXT | nullable |

### `chantiers`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | ex. `CHA-001` |
| client_id | TEXT FK → clients | |
| adresse | TEXT | |
| type_logement | TEXT | `maison` ou `appartement` |
| annee_construction | INTEGER | sert à la règle TVA (plus de 2 ans) |
| notes_brutes | TEXT | texte des notes de chantier |
| date_visite | DATE | |

### `devis`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | ex. `DEV-2026-0412` |
| chantier_id | TEXT FK → chantiers | |
| statut | TEXT | `brouillon`, `a_valider`, `envoye`, `signe`, `refuse` |
| date_creation | DATE | |
| date_envoi | DATE | nullable ; remplie quand le devis passe à `envoye` ; sert à l'alerte « sans réponse » |
| date_reponse | DATE | nullable |
| total_ht, total_tva, total_ttc | NUMERIC(10,2) | calculés par le code, jamais par le LLM |
| genere_par_ia | BOOLEAN | pour mesurer le gain |
| valide_par | TEXT | nullable ; qui a validé |
| duree_preparation_min | INTEGER | nullable ; pour chronométrer le gain |

### `lignes_devis`

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| devis_id | TEXT FK → devis | |
| produit_ref | TEXT | = `Produit.ref` du graphe |
| designation | TEXT | |
| quantite | NUMERIC(10,2) | |
| unite | TEXT | `u`, `m2`, `ml` |
| prix_unitaire_ht | NUMERIC(10,2) | |
| remise_pct | NUMERIC(5,2) | 0 par défaut |
| accord_id | TEXT | nullable ; = `Accord.id` du graphe |
| taux_tva | NUMERIC(4,2) | 5.5, 10 ou 20 |
| total_ht | NUMERIC(10,2) | |

### `factures`

| Colonne | Type | Note |
|---|---|---|
| id | TEXT PK | numéro lu sur la facture |
| fournisseur | TEXT | nom tel que lu |
| date_facture | DATE | |
| montant_ht, montant_ttc | NUMERIC(10,2) | |
| fichier_source | TEXT | nom du JPG |
| confiance_ocr | NUMERIC(3,2) | entre 0 et 1 ; sous 0.8, à vérifier à la main |

### `ecritures_compta`

| Colonne | Type | Note |
|---|---|---|
| id | SERIAL PK | |
| date_ecriture | DATE | |
| compte | TEXT | |
| libelle | TEXT | |
| debit, credit | NUMERIC(10,2) | |
| devis_id | TEXT | nullable ; rapprochement si possible |

À noter par P1 dans le README : les lignes du suivi XLSX qu'on n'a pas pu nettoyer, et pourquoi.

## 3. Modèle du graphe (P2, avec P3 pour le RAG)

### Nœuds

| Label | Propriétés principales |
|---|---|
| `Produit` | `ref` (clé), `nom`, `categorie` (fenêtre, porte, volet…), `unite`, `prix_achat_ht`, `prix_vente_ht`, `uw` (performance), `eligible_rge` |
| `Fournisseur` | `id` (clé), `nom`, `ville` |
| `Regle` | `id` (clé), `type` (`TVA` ou `RGE`), `libelle`, `taux` (pour TVA), `age_min_logement` (en années, ex. `2`), `travaux_energetiques` (`true` ou `false`), `condition` (texte lisible), `source` (texte officiel cité). Le code compare `age_min_logement` et `travaux_energetiques` au chantier ; `condition` sert seulement à l'affichage et au RAG. |
| `Accord` | `id` (clé), `remise_pct`, `date_debut`, `date_fin`, `conditions` (ex. minimum de commande) (si l'option nœud est retenue, voir §5) |
| `Client` | `id` (= `clients.id` SQL), `nom` (optionnel, à confirmer par P1 et P2) |
| `Chunk` | `id`, `texte`, `source` (fichier et page ou ligne), `embedding` (pour le RAG) |

### Relations

| Relation | Sens |
|---|---|
| `FOURNIT` | `(Fournisseur)-[:FOURNIT {prix_achat_ht}]->(Produit)` |
| `ACCORDE` | `(Fournisseur)-[:ACCORDE]->(Accord)` |
| `PORTE_SUR` | `(Accord)-[:PORTE_SUR]->(Produit)` |
| `S_APPLIQUE_A` | `(Regle)-[:S_APPLIQUE_A]->(Produit)` |
| `DECRIT` | `(Chunk)-[:DECRIT]->(Produit | Regle | Accord)`, pour que le RAG cite un nœud précis |
| `A_ACHETE` | `(Client)-[:A_ACHETE]->(Produit)`, optionnelle |

### Requêtes que P2 fournit à P3 et P4

Le graphe doit savoir répondre à ces quatre questions :

1. Prix de vente et fournisseur d'un produit, avec la remise de l'accord en vigueur à une date donnée.
2. Taux de TVA applicable à un produit pour un chantier donné (logement de plus de 2 ans, travaux d'efficacité énergétique…), avec la règle citée.
3. Accords qui expirent dans les N jours.
4. Les `Chunk` les plus proches d'une question (index vectoriel), avec leur nœud décrit.

## 4. Contrat d'API (P4 + Saran)

### Conventions

- Base : `/api`. JSON en entrée et en sortie, UTF-8, clés en `snake_case`.
- Montants : en euros, toujours précisés HT ou TTC dans le nom du champ (`total_ht`). Format selon la décision du §5 ; les exemples ci-dessous suivent la recommandation (chaînes décimales).
- Dates : ISO 8601 (`2026-12-14`).
- CORS : P4 autorise l'URL du front (en local et en ligne) dans la configuration CORS de l'API.
- Erreurs : code HTTP adapté et corps unique :

```json
{ "erreur": { "code": "DEVIS_INTROUVABLE", "message": "Le devis DEV-2026-9999 n'existe pas." } }
```

- Le front ne calcule aucun montant : il affiche ce que l'API renvoie.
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
| GET | `/api/alertes` | accords qui expirent, devis sans réponse | 4 |
| GET | `/api/brief` | brief du matin (bonus) | 5 |

### GET /api/tableau-de-bord

Paramètre optionnel : `?annee=2026`.

```json
{
  "periode": "2026",
  "nb_devis": 1084,
  "par_statut": { "brouillon": 12, "a_valider": 3, "envoye": 41, "signe": 702, "refuse": 326 },
  "taux_signature": "0.68",
  "ca_signe_ht": "512340.00",
  "ca_prevu_ht": "38900.00",
  "derniers_devis": [
    { "id": "DEV-2026-0412", "client": "Mme Durand", "statut": "envoye", "total_ttc": "4820.50", "date_envoi": "2026-12-02" }
  ]
}
```

Définitions à respecter par P1 et P4 :
- `taux_signature` = signés / (signés + refusés), hors devis encore en attente.
- `ca_prevu_ht` = somme des `total_ht` des devis `envoye`, non pondérée.

### POST /api/pre-devis

Entrée :

```json
{
  "notes": "Mme Durand, maison 1978 à Trélazé. Remplacer 4 fenêtres PVC 120x100 et 1 porte-fenêtre...",
  "client_id": "CLI-001",
  "chantier_id": null
}
```

`client_id` et `chantier_id` sont optionnels : si absents, l'agent les déduit des notes et les signale dans `points_a_verifier`.

Sortie (`201`) :

```json
{
  "id": "DEV-2026-0413",
  "statut": "a_valider",
  "client": { "id": "CLI-001", "nom": "Mme Durand" },
  "chantier": { "id": "CHA-087", "adresse": "Trélazé", "annee_construction": 1978 },
  "lignes": [
    {
      "produit_ref": "FEN-PVC-120",
      "designation": "Fenêtre PVC double vitrage 120x100",
      "quantite": "4",
      "unite": "u",
      "prix_unitaire_ht": "640.00",
      "remise_pct": "8.00",
      "accord_id": "ACC-03",
      "taux_tva": "5.5",
      "total_ht": "2355.20"
    }
  ],
  "totaux": { "total_ht": "2355.20", "total_tva": "129.54", "total_ttc": "2484.74" },
  "regles_appliquees": [
    { "id": "TVA-55-RENO", "libelle": "TVA 5,5 % pour travaux d'efficacité énergétique", "source": "Référentiel règles, ligne 3" }
  ],
  "points_a_verifier": [
    "Dimensions de la porte-fenêtre absentes des notes : produit non chiffré."
  ],
  "duree_ms": 18400
}
```

Contraintes :
- Le LLM structure les notes (produits, quantités, dimensions) ; le code calcule les prix, remises, TVA et totaux à partir du graphe.
- Quand l'agent ne peut pas déterminer une valeur, il la signale dans `points_a_verifier` au lieu de l'inventer.
- Délai : réponse en moins de 60 s ; le front affiche un indicateur d'attente. Au-delà : `504` avec code `LLM_DELAI_DEPASSE`.

### POST /api/devis/{id}/validation

Entrée :

```json
{
  "decision": "valide",
  "lignes": [ { "produit_ref": "FEN-PVC-120", "quantite": "5" } ],
  "valide_par": "Bruno"
}
```

- `decision` : `valide` ou `rejete`.
- `lignes` : optionnel ; seules les lignes corrigées. L'API recalcule les totaux.
- Sortie : le devis complet, au même format que `POST /api/pre-devis`, avec `statut` à `envoye` (validé) ou `refuse` (rejeté).

### POST /api/questions

Entrée :

```json
{ "question": "Quelle TVA pour des fenêtres dans une maison de 1978 ?" }
```

Sortie :

```json
{
  "reponse": "La TVA est de 5,5 % : les fenêtres posées dans un logement de plus de 2 ans pour améliorer la performance énergétique en bénéficient.",
  "sources": [
    { "type": "regle", "id": "TVA-55-RENO", "libelle": "TVA 5,5 % pour travaux d'efficacité énergétique", "extrait": "…" }
  ],
  "trouve": true
}
```

- `type` de source : `regle`, `produit`, `accord`, `fournisseur`, `document`.
- Si rien de pertinent n'est trouvé : `trouve: false`, `sources: []` et une réponse qui dit que l'information n'a pas été trouvée. L'API ne répond jamais sans source.

### GET /api/alertes

```json
[
  {
    "id": "ALR-ACC-03",
    "type": "accord_expire",
    "niveau": "attention",
    "message": "L'accord ACC-03 avec Menuiseries de l'Ouest expire le 31/12/2026.",
    "cible": { "type": "accord", "id": "ACC-03" },
    "date_echeance": "2026-12-31"
  },
  {
    "id": "ALR-DEV-2026-0398",
    "type": "devis_sans_reponse",
    "niveau": "info",
    "message": "Devis DEV-2026-0398 envoyé il y a 21 jours sans réponse.",
    "cible": { "type": "devis", "id": "DEV-2026-0398" },
    "date_echeance": null
  }
]
```

- `type` : `accord_expire` ou `devis_sans_reponse`.
- `niveau` : `info`, `attention`, `urgent`.
- Seuils proposés : accord qui expire dans 30 jours (urgent sous 7 jours) ; devis `envoye` sans réponse depuis 15 jours.

### GET /api/brief (bonus)

```json
{
  "date": "2026-12-18",
  "texte": "Bonjour Bruno. 2 alertes, 3 devis à valider…",
  "alertes": [],
  "devis_a_valider": []
}
```

### Travail en parallèle

D'ici lundi soir, P4 publie des réponses fictives conformes à ce contrat (routes qui renvoient les exemples ci-dessus). Saran branche le front dessus, et P4 remplace les fausses réponses par les vraies sans que le front change.

## 5. Décisions à trancher lundi

La colonne « Décision » se remplit en réunion.

| Sujet | Options | Recommandation | Concerne | Décision |
|---|---|---|---|---|
| Accord fournisseur dans le graphe | nœud `Accord` ou relation `PROPOSE` entre fournisseur et produit | Nœud. Un accord a des dates, une remise et des conditions, couvre parfois plusieurs produits, fait l'objet d'alertes et doit pouvoir être cité par le RAG avec un identifiant. | P2, P3 | |
| Format des montants | nombres ou chaînes décimales | Chaînes décimales (`"2355.20"`), pour éviter les erreurs d'arrondi des flottants entre Python, JSON et JavaScript. Le back calcule tous les totaux en `Decimal`, le front ne fait qu'afficher. | P1, P4, Saran | |
| Fournisseur du LLM | Claude ou celui de l'école | Claude par défaut, derrière une seule fonction d'appel choisie par variable d'environnement (`LLM_PROVIDER`). Si l'école fournit un modèle, il suffit de changer la variable. | P3, P4 | |
| Base graphe | Neo4j ou une alternative | Neo4j (AuraDB Free pour la mise en ligne) : l'index vectoriel intégré évite une deuxième base pour le RAG. | P2, P3 | |

## 6. Variables d'environnement

Documentées dans `.env.example`, jamais commitées avec des valeurs réelles.

| Variable | Utilisée par |
|---|---|
| `DATABASE_URL` | API |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | API, scripts de chargement du graphe |
| `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` | IA |
| `VITE_API_BASE_URL` | front |

## 7. Jalons

| Date | Jalon | Responsable |
|---|---|---|
| Lun. 14 déc. | Contrats figés (ce document), réponses fictives de l'API en ligne | tous ; P4 pour les réponses fictives |
| Mar. 15 et mer. 16 déc. | Chacun avance sur sa brique ; point de 10 min chaque matin | tous |
| Jeu. 17 déc. soir | Tout branché de bout en bout sur l'URL en ligne | Saran vérifie |
| Ven. 18 déc. | Démo, vidéo de 10 min, README (architecture, limites) rendus | Saran, avec tous |

Règle de preuve pour la démo et le README : chaque gain annoncé est chronométré (75 min par devis à la main contre `duree_ms` + temps de validation), chaque test peut être rejoué, et chaque limite connue est écrite.
