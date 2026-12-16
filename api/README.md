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
| GET `/api/sante` | `base` : `ok` ou `indisponible` ; `llm` : `fictif` ou `branche` | réel |
| GET `/api/tableau-de-bord?annee=` | table `devis` (SQL de P1), mêmes définitions que la vue `v_tableau_de_bord` ; année en cours par défaut | réel |
| GET `/api/devis?statut=` | tables `devis`, `chantiers`, `clients` | réel |
| GET `/api/devis/{id}` | idem + `lignes_devis` + anomalies `a_verifier` du devis | réel |
| GET `/api/alertes` | accords : `data/clean/graphe/accords.csv` ; devis sans réponse : SQL | réel |
| POST `/api/pre-devis` | `ia.agent.pre_devis()` de P3 (exemple du contrat tant que `ia/agent.py` n'existe pas), puis **enregistré en base** en `a_valider` | réel ; IA en attente de P3 (#52) |
| POST `/api/devis/{id}/validation` | exemple du contrat | fictif (#52) |
| POST `/api/questions` | `ia.rag.repondre()` de P3 ; exemple du contrat tant que `ia/rag.py` n'existe pas | branché, en attente de P3 (#52) |
| GET `/api/brief` | exemple du contrat | fictif (bonus #54) |

Tout l'accès aux données est dans `api/donnees.py`, tous les appels à l'IA dans `api/appels_ia.py`.

Enregistrement d'un pré-devis : l'API attribue le numéro (`D2026-096`, `097`…), retrouve le client par son nom
(ou le crée), réutilise le chantier s'il appartient à ce client (sinon en crée un), et écrit dans `devis` et
`lignes_devis`. Ce que le schéma de P1 ne prévoit pas (règles, mentions, points à vérifier, durées) va dans une
table `devis_ia` créée par l'API. Si l'IA échoue, rien n'est écrit.

Appels à l'IA : l'API coupe au bout de 60 s (`504 LLM_DELAI_DEPASSE`) et mesure `duree_ms` si l'agent ne le fait pas.
Les tests remplacent l'IA par de fausses fonctions (`api/tests/test_appels_ia.py`) : ni clé ni appel payant.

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
  `ROUTE_INTROUVABLE` (404), `BASE_INDISPONIBLE` (503, base non générée), `LLM_DELAI_DEPASSE` (504, plus de 60 s),
  `LLM_NON_CONFIGURE` (503, clé absente ou refusée), `LLM_ERREUR` (502, autre erreur du LLM).

## Limites connues

- Les devis du suivi de Bruno n'ont pas de lignes (le suivi ne donne que le total) : `lignes` est vide,
  et un point à vérifier le dit.
- 20 devis n'ont pas de taux de TVA dans le suivi : `total_tva` et `total_ttc` valent `null`.
- Les 30 devis `envoye` ont tous plus de 15 jours : ils remontent tous en alerte « sans réponse ».
- Les alertes d'accords lisent encore `accords.csv` ; le graphe de P2 est fusionné, passage à `requetes.alertes(G)` à faire.
- Hébergement gratuit : la base est recréée à chaque redéploiement, donc **les pré-devis enregistrés depuis
  le copilote disparaissent** (accepté pour la démo ; Supabase en bonus). Premier appel lent après 15 min d'inactivité.
- La validation ne recalcule pas encore les lignes corrigées (#52, en cours).
- Tant que l'IA n'est pas branchée, le pré-devis enregistré est l'exemple du contrat, signalé en tête des points à vérifier.
- Au-delà de 60 s, l'API répond 504 mais l'appel au LLM continue en arrière-plan jusqu'à sa propre limite (2 × 25 s, `ia/llm.py`).
- Quand P3 livrera l'agent, ajouter `-r ia/requirements.txt` à la Build Command de Render et `LLM_API_KEY` dans ses variables.
