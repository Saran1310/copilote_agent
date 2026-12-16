# IA : RAG sourcé et agent de pré-devis (P3)

## Ce que l'API appelle

| Route (contrat §4) | Fonction | Ticket |
|---|---|---|
| `POST /api/questions` | `ia.rag.repondre(question) -> dict` | #46 |
| `POST /api/pre-devis` | `ia.agent.pre_devis(notes, client_id=None, chantier_id=None) -> dict` | #47 |

Les deux fonctions rendent exactement le JSON décrit dans `docs/contrats.md`.

## Extraction des notes (première étape de #47)

`extraire_notes(notes)`, dans `extraction.py`, envoie la note au LLM et rend une fiche avec le chantier, les ouvrages et les points à vérifier. Le format de la fiche est dans `schemas.py`. On n'y met pas les prix, la TVA ni les références produit, c'est le code qui ira les chercher dans le graphe. Les formats de l'API restent dans `api/schemas.py`.

Tous les appels au LLM passent par `appeler_llm()`, dans `llm.py`, qui lit `LLM_PROVIDER`, `LLM_API_KEY` et `LLM_MODEL` dans le `.env`. `LLM_PROVIDER` vaut `claude` ou `gemini`. On s'arrête après 2 essais de 25 s.

Essais du 16/12 sur les 4 notes : `gemini-3.5-flash-lite` donne des fiches conformes à chaque passage, en 2 à 6 s par note. `gemini-3.6-flash` donne aussi des fiches justes, mais il dépasse parfois le délai ou le quota de notre clé. Limite : ce sont les notes qui ont servi à écrire le prompt, il faudra l'essayer sur d'autres.

Installation : `pip install -r ia/requirements.txt`

## Calcul du pré-devis (`agent.py`, #47)

`pre_devis()` extrait la fiche, puis `chiffrer()` fait tout le reste sans LLM. Chaque ouvrage est associé à un produit du référentiel, et le graphe de P2 donne le prix, le temps de pose, la TVA, les majorations et l'accord. Les montants sont calculés en `Decimal`.

Un ouvrage n'est pas chiffré s'il manque une information (quantité, matériau, vantaux) ou si le référentiel n'a pas de produit sûr. Il apparaît alors dans `points_a_verifier`. C'est le cas de toute la note Tilleuls, qui donne un total de 0 €.

Essai du 16/12 avec `gemini-3.5-flash-lite` : les 4 notes passent, en 2 à 4 s chacune.

Limites :

- le prix est celui du format catalogue, même si la note donne d'autres dimensions (c'est signalé) ;
- toute dépose est comptée comme totale, à +25 % (c'est signalé aussi) ;
- l'agent n'enregistre rien. Le numéro de devis est le suivant dans `devis.csv`, donc deux pré-devis de suite ont le même. C'est à l'API de les enregistrer.

## Jeu de tests rejouable (#48)

- `tests/cas/questions.json` : 12 questions au référentiel, avec la réponse et les sources attendues. Deux sont hors référentiel : le copilote doit répondre « non trouvé », sans source.
- `tests/cas/pre_devis.json` : les 4 notes de chantier du dossier `05-Notes-de-chantier`, avec les produits, quantités, TVA, règles et points à vérifier attendus.
- `extraction_attendue`, dans `pre_devis.json` : la fiche que le LLM doit tirer de chaque note. « PE » y est lu comme porte d'entrée, d'après la référence `PE-ALU` des tarifs de Bruno.
- `tests/test_extraction.py` : l'appel au LLM et ses erreurs, testés avec un faux serveur, sans clé.
- `tests/test_agent.py` : le calcul du pré-devis, sans clé, à partir des fiches attendues.
- `tests/verifier.py` : compare une sortie à un cas et liste les écarts.

Les réponses attendues viennent du référentiel, et le champ `pourquoi` de chaque cas explique le raisonnement. Deux pièges à connaître :

- la baie des Gaudin relève de `RGE-BAIE-02` (Uw ≤ 1,40), pas de `RGE-FEN-01` comme sur la slide du kick-off ;
- le volet solaire Bubendorff a un Delta R de 0,22, la règle demande strictement plus : pas de TVA à 5,5 %.

Lancer les tests, depuis la racine du dépôt :

```
python -m unittest discover -s ia/tests -t . -v
```

Les tests de bout en bout (`test_ia_bout_en_bout.py`) appellent le vrai LLM : ils sont payants, et ignorés sans `LLM_API_KEY`. Ceux du RAG attendent aussi `ia/rag.py`.
