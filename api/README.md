# API (P4)

API FastAPI du copilote, conforme au contrat du groupe (`docs/contrats.md`, section 4).

**État : réponses fictives.** Chaque route renvoie l'exemple du contrat pour que le front
puisse se brancher tout de suite. Les vraies réponses (base SQL de P1, graphe de P2, LLM de P3)
remplaceront les fausses sans changer le format.

## Lancer

Depuis la racine du dépôt :

```bash
pip install -r api/requirements.txt
cp .env.example .env            # puis remplir si besoin
uvicorn api.main:app --reload   # http://localhost:8000/docs
python -m pytest api/tests      # tests rejouables
```

## Routes

| Méthode | Route | État |
|---|---|---|
| GET | `/api/sante` | fictif |
| GET | `/api/tableau-de-bord?annee=` | fictif |
| GET | `/api/devis?statut=` | fictif |
| GET | `/api/devis/{id}` | fictif (seul `D2026-096` existe, sinon 404) |
| POST | `/api/pre-devis` | fictif |
| POST | `/api/devis/{id}/validation` | fictif (change le statut, ne recalcule pas encore les lignes corrigées) |
| POST | `/api/questions` | fictif |
| GET | `/api/alertes` | fictif |
| GET | `/api/brief` | fictif |

## Conventions

- Montants en chaînes décimales (`"572.50"`), calculés en `Decimal` côté back.
- Erreurs au format `{"erreur": {"code", "message"}}` : `DEVIS_INTROUVABLE`, `ENTREE_INVALIDE`
  (422), `ROUTE_INTROUVABLE`.
- CORS : origines dans `CORS_ORIGINS` (variable ajoutée au §6 du contrat, à valider).

## Limites connues

- Le contrat ne fixe pas le format de `GET /api/devis` : on reprend celui de `derniers_devis`.
- Le contrat ne fixe pas le format de `GET /api/sante` : `statut`, `mode`, `base`, `graphe`, `llm`.
