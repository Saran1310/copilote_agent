# Front (P5)

Interface du copilote de Bruno : Vite + React (JavaScript) + react-router-dom, CSS classique,
en français. Elle suit le contrat du groupe (`docs/contrats.md`, section 4) et ne calcule aucun
montant : elle met en forme les chaînes renvoyées par l'API.

## Lancer

L'API doit tourner (voir `api/README.md`, par défaut sur http://localhost:8000).

```bash
cd front
npm install
npm run dev                  # http://localhost:5173
npm test                     # tests de mise en forme (node --test, sans dépendance)
npm run build                # version de production dans dist/
```

Configuration : `VITE_API_BASE_URL` (URL de l'API, sans `/api`) est lue dans le `.env` de la
racine du dépôt (`envDir: '..'` dans `vite.config.js`), comme les variables de l'API (contrat, §6).
Copier `.env.example` en `.env` à la racine suffit. L'API doit autoriser l'URL du front dans
`CORS_ORIGINS`.

Lint : `npm run lint` lance oxlint (dépendance de développement, configuration dans `.oxlintrc.json`).

## Pages

| Page | Route du front | Routes de l'API |
|---|---|---|
| Tableau de bord | `/` | `GET /api/tableau-de-bord`, `GET /api/devis`, `GET /api/alertes` |
| Brief du jour (bonus) | `/brief` | `GET /api/brief` |
| Devis, filtrables par statut | `/devis?statut=` | `GET /api/devis?statut=` |
| Pré-devis + décision de Bruno | `/pre-devis` | `POST /api/pre-devis`, `POST /api/devis/{id}/validation` |
| Détail d'un devis | `/devis/:id` | `GET /api/devis/{id}`, `POST /api/devis/{id}/validation` |
| Questions sourcées | `/questions` | `POST /api/questions` |
| Alertes | `/alertes` | `GET /api/alertes`, `GET /api/devis?statut=envoye` |

L'état de connexion en haut à droite appelle `GET /api/sante`.

## Organisation

```
src/
  api/client.js        seul endroit qui parle à l'API ; traduit les erreurs pour Bruno
                       (le détail technique part dans la console)
  pages/               une page par fonctionnalité
  components/          briques réutilisables : MiseEnPage (barre latérale / onglets mobile),
                       CarteIndicateur, BadgeStatut, Bouton, TableauDevis, DocumentDevis,
                       Source, Confirmation, Message, MessageErreur, Chargement, Icone
  styles/              base.css (couleurs, typo), mise-en-page.css, composants.css
  format.js            mise en forme des montants, taux, dates ; libellés des statuts
  hooks.js             useChargement : chargement, erreur, recharger
tests/format.test.js   tests de mise en forme
```

## Règles respectées

- Aucun calcul de montant : quand Bruno corrige une quantité, le montant de la ligne affiche
  « recalculé à la validation » et c'est l'API qui renvoie les nouveaux totaux.
- Un pré-devis n'est jamais validé sans confirmation explicite de Bruno.
- Toute valeur `null` s'affiche « Non renseigné » ou équivalent ; rien n'est inventé.
- Navigation au clavier (lien « Aller au contenu », focus visible), boutons de 48 px de haut,
  barre d'onglets en bas sur téléphone, tableaux en cartes sur petit écran.
