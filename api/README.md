# API (P4)

API FastAPI du copilote, conforme au contrat du groupe (`docs/contrats.md`, section 4).

**État :** tableau de bord, devis et alertes lisent les **vraies données** (ticket #51).
Pré-devis, validation, questions et brief renvoient encore les exemples du contrat :
ils seront branchés sur l'IA de P3 au ticket #52.

## Lancer

Depuis la racine du dépôt :

```bash
pip install -r requirements.txt -r api/requirements.txt
python -m src.ingest.run_all      # fabrique data/clean/ateliers_michel.db (pipeline de P1)
uvicorn api.main:app --reload     # http://localhost:8000/docs
python -m pytest api/tests        # tests rejouables
```

Les tests relancent le pipeline de P1 dans un dossier temporaire : ils ne modifient pas `data/clean`.

## D'où viennent les données

| Route | Source | État |
|---|---|---|
| GET `/api/sante` | indique si la base répond (`base: ok` ou `indisponible`) | réel |
| GET `/api/tableau-de-bord?annee=` | table `devis` (SQL de P1), mêmes définitions que la vue `v_tableau_de_bord` ; année en cours par défaut | réel |
| GET `/api/devis?statut=` | tables `devis`, `chantiers`, `clients` | réel |
| GET `/api/devis/{id}` | idem + `lignes_devis` + anomalies `a_verifier` du devis | réel |
| GET `/api/alertes` | accords : `data/clean/graphe/accords.csv` ; devis sans réponse : SQL | réel |
| POST `/api/pre-devis` | exemple du contrat | fictif (#52) |
| POST `/api/devis/{id}/validation` | exemple du contrat | fictif (#52) |
| POST `/api/questions` | exemple du contrat | fictif (#52) |
| GET `/api/brief` | exemple du contrat | fictif (bonus #54) |

Tout l'accès aux données est dans `api/donnees.py`.

Seuils des alertes : accord qui expire dans 30 jours (urgent sous 7 jours), produit d'un fournisseur
dont l'accord est inactif ou expiré (`hors_accord`), devis `envoye` sans réponse depuis 15 jours.
La date du jour est prise à l'heure de Paris, même sur un serveur en UTC.

## Déploiement (Render)

- Build Command : `pip install -r requirements.txt -r api/requirements.txt && python -m src.ingest.run_all`
- Start Command : `uvicorn api.main:app --host 0.0.0.0 --port $PORT`
- Variables : `PYTHON_VERSION=3.13.0`, `CORS_ORIGINS` (URL du front)

La base SQLite est recréée à chaque déploiement à partir des données du dépôt.

## Conventions

- Montants en chaînes décimales (`"572.50"`), calculés en `Decimal` côté back.
- Erreurs au format `{"erreur": {"code", "message"}}` : `DEVIS_INTROUVABLE` (404), `ENTREE_INVALIDE` (422),
  `ROUTE_INTROUVABLE` (404), `BASE_INDISPONIBLE` (503, base non générée).

## Limites connues

- Les devis du suivi de Bruno n'ont pas de lignes (le suivi ne donne que le total) : `lignes` est vide,
  et un point à vérifier le dit.
- 20 devis n'ont pas de taux de TVA dans le suivi : `total_tva` et `total_ttc` valent `null`.
- Les 30 devis `envoye` ont tous plus de 15 jours : ils remontent tous en alerte « sans réponse ».
- Les accords viennent des CSV de P1, pas encore du graphe de P2 (pas encore fusionné).
- Hébergement gratuit : base effacée à chaque redéploiement (sans gravité tant que l'API ne fait que lire),
  premier appel lent après 15 min d'inactivité.
- `GET /api/devis/D2026-096` (le pré-devis fictif) renvoie 404 : le pré-devis n'est pas encore enregistré en base.
