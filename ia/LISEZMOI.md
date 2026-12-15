# IA : RAG sourcé et agent de pré-devis (P3)

## Ce que l'API appelle

| Route (contrat §4) | Fonction | Ticket |
|---|---|---|
| `POST /api/questions` | `ia.rag.repondre(question) -> dict` | #46 |
| `POST /api/pre-devis` | `ia.agent.pre_devis(notes, client_id=None, chantier_id=None) -> dict` | #47 |

Les deux fonctions rendent exactement le JSON décrit dans `docs/contrats.md`.

## Jeu de tests rejouable (#48)

- `tests/cas/questions.json` : 12 questions au référentiel, avec la réponse et les sources attendues. Deux sont hors référentiel : le copilote doit répondre « non trouvé », sans source.
- `tests/cas/pre_devis.json` : les 4 notes de chantier du dossier `05-Notes-de-chantier`, avec les produits, quantités, TVA, règles et points à vérifier attendus.
- `tests/verifier.py` : compare une sortie à un cas et liste les écarts.

Les réponses attendues sont établies à la main à partir du référentiel ; la colonne `pourquoi` de chaque cas donne le raisonnement. Deux pièges sont couverts :

- la baie des Gaudin relève de `RGE-BAIE-02` (Uw ≤ 1,40), pas de `RGE-FEN-01` comme sur la slide du kick-off ;
- le volet solaire Bubendorff a un Delta R de 0,22, la règle demande strictement plus : pas de TVA à 5,5 %.

Lancer les tests, depuis la racine du dépôt :

```
python -m unittest discover -s ia/tests -t . -v
```

Les tests de bout en bout (`test_ia_bout_en_bout.py`) sont ignorés tant que `ia/rag.py` et `ia/agent.py` n'existent pas, ou sans `LLM_API_KEY`.
