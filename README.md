# Copilote des Ateliers Michel

Application web pour Bruno, menuisier RGE près d'Angers. Il y colle ses notes de chantier et récupère un pré-devis chiffré, qu'il relit avant tout envoi. Il peut aussi interroger ses règles de TVA et ses accords fournisseurs, et suivre ses devis et ses alertes. Projet de groupe du hackathon HETIC (MD5 Data & IA, du 14 au 18 décembre 2026). Les données des Ateliers Michel sont fictives.

## En ligne

| | URL |
|---|---|
| Application (Vercel) | https://copilote-agent.vercel.app |
| API (Render) | https://copilote-agent.onrender.com/api/sante |
| Documentation de l'API | https://copilote-agent.onrender.com/docs |

L'hébergement est gratuit. Après 15 minutes sans visite, l'API s'endort et le premier écran peut mettre jusqu'à une minute à charger. L'application affiche un message pendant ce temps.

## Pages

| Page | Usage | Route de l'API |
|---|---|---|
| Tableau de bord | devis à valider, en attente et signés, alertes, CA signé et CA prévu HT | `GET /api/tableau-de-bord`, `GET /api/devis` |
| Brief du jour | le point du matin, rédigé à partir de la base | `GET /api/brief` |
| Devis | liste filtrable par statut et détail d'un devis | `GET /api/devis?statut=`, `GET /api/devis/{id}` |
| Pré-devis | notes collées, pré-devis à relire, quantités modifiables, validation ou rejet | `POST /api/pre-devis`, `POST /api/devis/{id}/validation` |
| Questions | réponse sourcée sur la TVA, les produits ou les accords | `POST /api/questions` |
| Alertes | accords qui expirent, produits hors accord, devis sans réponse depuis plus de 15 jours | `GET /api/alertes` |

Aucun prix ne part chez le client sans la validation de Bruno. Les montants sont calculés par le code à partir du graphe, jamais par le LLM ni par le front. Quand le copilote ne trouve aucune source, il le dit.

## Architecture

```
données brutes (data/raw)  -> pipeline P1 (src/ingest)  -> base SQLite (data/clean)
                                                         -> CSV du graphe (data/clean/graphe)
graphe P2 (graphe/, networkx)  <- produits, fournisseurs, règles, accords
IA P3 (ia/)       : lecture des notes par le LLM, chiffrage par le code, RAG sourcé
API P4 (api/)     : FastAPI, lit la base et le graphe, appelle l'IA, enregistre les pré-devis
front P5 (front/) : React, seul client de l'API, ne calcule aucun montant
```

| Dossier | Contenu | Documentation |
|---|---|---|
| `src/ingest/`, `db/` | nettoyage des données et base SQL | section Pipeline données ci-dessous |
| `graphe/` | graphe de connaissances (22 produits, 9 fournisseurs, 9 règles, 5 accords) | `graphe/LISEZMOI.md` |
| `ia/` | lecture des notes, agent de pré-devis, RAG | `ia/LISEZMOI.md` |
| `api/` | API FastAPI, 9 routes | `api/README.md` |
| `front/` | interface Vite + React | `front/README.md` |
| `docs/` | contrat d'API du groupe, écarts entre le front et le contrat | `docs/contrats.md` |

Stack : Python 3.13, SQLite (PostgreSQL possible), networkx pour le graphe (avec une version Cypher pour Neo4j dans `graphe/graphe_neo4j.cypher`), Groq (`openai/gpt-oss-120b`) pour le LLM, FastAPI, React 19 avec Vite.

## Lancer en local

Il faut Python 3.13, Node 20 ou plus, et une clé Groq. Sans clé, le pré-devis et les questions renvoient `LLM_NON_CONFIGURE`.

```bash
# 1. Configuration : copier l'exemple et renseigner LLM_API_KEY
cp .env.example .env

# 2. Données et API (terminal 1)
pip install -r requirements.txt -r api/requirements.txt -r ia/requirements.txt
python -m src.ingest.run_all            # crée data/clean/ateliers_michel.db
uvicorn api.main:app --reload           # http://localhost:8000/docs

# 3. Front (terminal 2)
cd front
npm install
npm run dev                             # http://localhost:5173
```

Sous Windows (PowerShell), utilisez `Copy-Item .env.example .env`, puis `py -m venv .venv` et `.venv\Scripts\python -m pip install …` pour garder les dépendances dans le projet.

## Tests

| Commande | Périmètre | Résultat au 16/12 |
|---|---|---|
| `python -m pytest` | pipeline de données | 288 OK |
| `python -m pytest api/tests` | les 9 routes, validation, erreurs, brief | 80 OK |
| `python -m pytest ia/tests` | lecture des notes, agent, RAG (LLM simulé) | 65 OK |
| `python -m pytest graphe/tests` | graphe et requêtes | 31 OK |
| `cd front && npm test && npm run lint && npm run build` | mise en forme, lint, build | 5 OK |

Aucun test n'appelle le vrai LLM, donc on peut les relancer gratuitement.

## Résultats mesurés

Mesures du 16/12/2026 sur la version en ligne, avec Groq :
- Le pré-devis tiré des notes Gaudin sort en 5,7 s, contre 75 minutes à la main. Son total (4 785,88 € HT) est le même que celui du calcul manuel.
- Après une correction de quantité, l'API recalcule les lignes et les totaux, et le devis passe à « Envoyé ». Une deuxième validation du même devis est refusée (409).
- L'IA a produit 27 pré-devis justes sur 27, et 51 réponses justes sur 54 (détail dans `ia/LISEZMOI.md`).
- Le parcours complet marche sur https://copilote-agent.vercel.app : tableau de bord, pré-devis, validation, question, brief et alertes.
- Le front mesure le temps de relecture de Bruno et l'enregistre avec chaque devis validé (`duree_validation_ms`).

## Limites

- Render recrée la base à chaque redéploiement, donc les pré-devis créés depuis l'application sont perdus. Pour la démo, c'est acceptable. La suite serait de les stocker dans Supabase (PostgreSQL).
- Le premier chargement est lent après 15 minutes d'inactivité, le temps que Render réveille l'API.
- Les devis repris du suivi de Bruno n'ont pas de lignes, puisque le suivi ne donne que le total, et 20 d'entre eux n'ont pas de taux de TVA.
- Un ouvrage sans produit fiable dans le référentiel n'est pas chiffré. Il apparaît alors dans les points à vérifier.
- Valider un devis le passe directement à « Envoyé ». Il n'existe pas encore d'état « validé, pas encore transmis » (`docs/front-ecarts-contrat.md`, point 1). L'application n'envoie rien au client elle-même.
- Les contrôles croisés du graphe (TVA à 5,5 % sans justificatif, temps de pose dépassé) n'apparaissent pas encore dans les alertes.

Les autres limites sont détaillées par partie dans `api/README.md`, `ia/LISEZMOI.md`, `graphe/LISEZMOI.md` et `docs/front-ecarts-contrat.md`.

## Équipe

| Rôle | Membre | Partie |
|---|---|---|
| P1 | Ahmed philip | données et SQL |
| P2 | Toure Arouna | graphe de connaissances et règles |
| P3 | Tchatchoua Biolohf | IA, RAG et agent de pré-devis |
| P4 | Pouth Iris | API |
| P5 | Diabagate Saran | front, déploiement, Git, gestion de projet |

Pour contribuer, voir `CONTRIBUTING.md` : une branche par ticket, et une PR avec une approbation pour entrer dans `main`.## Pipeline donn├®es (axe Donn├®es & SQL)

Nettoie les fichiers bruts de `data/raw/` et les saisies manuelles de `data/manual/` (jamais modifi├®s) et produit une base conforme
au contrat du groupe (section 2).

```bash
pip install -r requirements.txt
python -m src.ingest.run_all     # depuis la racine du d├®p├┤t
python -m pytest                 # tests
```

Sorties dans `data/clean/` :

- `ateliers_michel.db` : base SQLite locale, non commit├®e. Le sch├®ma `db/schema.sql` est en syntaxe
  PostgreSQL ; pour SQLite, le pipeline applique seulement les traductions list├®es dans
  `run_all.TRADUCTIONS_SQLITE` (`SERIAL`, arithm├®tique de dates des vues) ;
- un CSV par table (UTF-8, s├®parateur `,`, d├®cimales `.`, dates ISO) ;
- `graphe/` : produits (22 : 14 du r├®f├®rentiel, 8 de Bruno), fournisseurs, r├¿gles et accords
  pour le graphe (contrat, section 3) ;
- `devis_pdf/lignes_extraites.csv` : toutes les lignes lues dans les vieux devis PDF ;
- `rapport_qualite.md` : r├¿gles appliqu├®es, doublons, anomalies ├á v├®rifier.

Vues : `v_tableau_de_bord` (effectifs par statut, `taux_signature` = sign├®s / (sign├®s + refus├®s),
`ca_prevu_ht` = somme des `total_ht` des devis envoy├®s) et `v_devis_sans_reponse` (devis envoy├®s
sans r├®ponse depuis 15 jours ou plus, au jour de la requ├¬te).

Chaque valeur nettoy├®e garde sa valeur brute dans `<colonne>_source`. La table `anomalies`
trace les valeurs non nettoy├®es (`a_verifier`), corrig├®es par hypoth├¿se (`corrigee`) et les
lignes ├®cart├®es (`ignoree`).

Factures fournisseurs : pas d'OCR. Les 6 factures scann├®es sont transcrites ├á la main dans
`data/manual/factures_saisies.csv` et `data/manual/lignes_facture_saisies.csv` (s├®parateur `;`,
point d├®cimal), puis charg├®es dans `factures` et `lignes_facture` avec `confiance_ocr` = 1.0
(saisie v├®rifi├®e). Les r├®fs lues sur les factures (`FENPVC2V`, `PF PVC`ÔÇª) sont ajout├®es ├á
`produits_alias` (source `facture`).

Chaque source peut aussi ├¬tre lanc├®e seule pour contr├┤le :
`python -m src.ingest.devis` (ou `poses`, `compta`, `referentiel`, `devis_pdf`, `factures`).

### R├®sum├® des anomalies

279 anomalies : 216 ├á v├®rifier, 57 corrig├®es par hypoth├¿se, 6 lignes ├®cart├®es.
Le d├®tail est dans `data/clean/rapport_qualite.md`.

| Source | ├Ç v├®rifier | Principaux probl├¿mes |
|---|---:|---|
| Suivi des devis | 90 | statut vide (22), TVA 5,5 % sans mention RGE (20), TVA absente ou ┬½ ? ┬╗ (20), lignes ┬½ doublon ? ┬╗ et doublons possibles (18), jour et mois peut-├¬tre invers├®s (6), relances contradictoires (4) |
| Export compta | 69 | avoirs fournisseurs pass├®s au d├®bit (28), sens bancaire inhabituel (14), d├®bit et cr├®dit sur la m├¬me ├®criture (10), ├®critures sans montant (9), virements sans client (8) |
| Planning des poses | 29 | heures r├®elles absentes (17), poseur sur deux chantiers le m├¬me jour (12) |
| Vieux devis PDF | 14 | aucun des 5 PDF ne correspond au suivi (num├®ro absent, au format `DVÔÇª`, ou attribu├® ├á un autre client) : rien n'est rattach├® et `lignes_devis` reste vide ; nom de fichier diff├®rent du client (5), TVA r├®duite sans attestation (2), TTC faux d'un centime (1), pose sans montant (1) |
| Factures fournisseurs | 11 | les 6 factures sont absentes de l'export compta (6), ┬½ voir avoir ┬╗ sur FA5369 et FA9615 (2), ┬½ pay├® chq 12/03 ┬╗ sur 2026/5758, dat├®e du 01/09 (1), nom de scan ├á l'accent ab├«m├® au d├®zippage (`NumeÔòá├╝risation`, 2 fichiers non renomm├®s ; `fichier_source` garde le nom exact) ; les totaux recalcul├®s tombent tous juste |
| R├®f├®rentiel | 3 | r├¿gles de majoration qui portent un taux de TVA |

Corrig├®es par hypoth├¿se (57) : ann├®e 2026 ajout├®e aux dates (33), statut ┬½ ok ┬╗ pris pour sign├® (9),
├®tage sans ascenseur d├®duit d'une remarque (9), prix ┬½ ~ ┬╗ pris tels quels (3), relances lues dans
le statut (2), note retir├®e d'un nom de fournisseur (1).
Lignes ├®cart├®es (6) : les 3 lignes marqu├®es `DOUBLON` et 3 lignes vides du suivi.
