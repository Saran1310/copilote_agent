# Règles du dépôt

- Une branche par tâche : feat/nom-court (ex. feat/page-alertes), fix/... pour une correction.
- Jamais de push direct sur main.
- Chaque changement passe par une pull request, relue par une autre personne du groupe.
- Commits courts et clairs : "ajoute la page alertes", "corrige le calcul TVA".
- Aucun secret dans le code : les clés vont dans .env (jamais commité), et on documente les variables dans .env.example.

## Dossiers
- data/ : données et base SQL (P1)
- graphe/ : graphe de connaissances et règles (P2)
- ia/ : RAG et agent (P3)
- api/ : API FastAPI (P4)
- front/ : site (P5)
- docs/ : contrats et décisions
