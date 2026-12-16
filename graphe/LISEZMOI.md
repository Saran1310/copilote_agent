# Le graphe de connaissances des Ateliers Michel

## C'est quoi, un graphe ? (en une phrase)

Des **points** (les choses : un produit, un fournisseur, une règle) reliés par des **flèches** (les liens : « est fourni par », « peut bénéficier de »). Pour répondre à une question, on **suit les flèches**.

## Pourquoi networkx (et pas Neo4j) ?

- **networkx** est une simple bibliothèque Python. Pas de serveur à installer, pas de mot de passe, pas de compte cloud. Le camarade de l'API (FastAPI) peut l'importer en une ligne, et ça se déploie partout.
- Le graphe est petit (56 points, 116 flèches) : pas besoin d'une base de données lourde.
- Si le prof veut voir du Neo4j, le fichier `graphe_neo4j.cypher` contient **le même graphe** en langage Neo4j : on le colle dans Neo4j et c'est fini.

## D'où viennent les données ?

Des CSV propres préparés par P1 (Hamed) dans `data/clean/graphe/` :

| Fichier | Lignes | Ce qu'il contient |
|---|---|---|
| `produits.csv` | 22 | 14 produits du référentiel + 8 produits de Bruno (`catalogue = bruno`) |
| `fournisseurs.csv` | 9 | 6 du référentiel + FenêtrAlu, Kpro, Menuiz'Ouest |
| `regles.csv` | 9 | règles RGE, TVA et majorations |
| `accords.csv` | 5 | accords fournisseurs (`ACC-KLINE`…) |

Ces 4 fichiers sont copiés tels quels dans cette branche, pour que le graphe marche avant la fusion de la PR de Hamed (même contenu : pas de conflit).

Les noms suivent `docs/contrats.md` : un fournisseur s'appelle `KLINE`, un accord `ACC-KLINE`, comme dans les tables SQL.

Le graphe ajoute ce que les CSV ne disent pas (dans `construire_graphe.py`) :
- quelle catégorie va avec quelle règle RGE ;
- la catégorie des 8 produits de Bruno (déduite de leur nom) ;
- `age_min_logement` et `travaux_energetiques` de chaque règle (le contrat les confie à P2) ;
- les équivalences évidentes entre un produit de Bruno et un produit du référentiel.

## Le modèle : 6 sortes de points

| Point | Combien | Exemple |
|---|---|---|
| Produit | 22 | KL-BAIE-ALU-02 (baie coulissante alu, Uw 1,40), FEN-PVC-2V (Bruno) |
| Catégorie | 8 | Baies Vitrées |
| Fournisseur | 9 | KLINE (K-Line) |
| Accord | 5 | ACC-KLINE : -8 %, jusqu'au 31/12/2026 |
| Règle | 9 | RGE-BAIE-02 : baie avec Uw ≤ 1,40 |
| Taux TVA | 3 | 5,5 %, 10 %, 20 % |

## Les flèches (les relations)

```
Accord ◄─ACCORDE── Fournisseur ──FOURNIT──► Produit ──EST_UN──► Catégorie
                                                                         │
                                       PEUT_BENEFICIER_DE (si assez isolant)
                                       SINON (sinon)
                                       SOUMISE_A (agencement)
                                                                         ▼
                                                                       Règle ──DONNE_TAUX──► Taux TVA
```

Deux flèches du contrat en plus :
- `S_APPLIQUE_A` : Règle → Produit, un raccourci du chemin par la catégorie (pas dessiné sur l'image, pour qu'elle reste lisible).
- `EQUIVALENT_A` : produit de Bruno → produit du référentiel, seulement quand c'est évident : FEN-PVC-2V → PVC-FEN-CONF-04, PF-PVC → PVC-PORTE-FEN-05, PE-ALU → KL-PORTE-ALU-03, VR-ELEC → VR-ELEC-SOMFY-09. Pas d'équivalent sûr pour FEN-ALU-1V, BAIE-ALU-240, FEN-BOIS-2V et VB-BOIS.

Les 3 règles de **majoration** (dépose, étage sans ascenseur, hyper-centre) concernent un **chantier**, pas un produit. Elles seront reliées quand on ajoutera les chantiers (étape 4).

Voir le dessin : `graphe.png` (une colonne par sorte de point, on lit de gauche à droite).

## Le raisonnement « quelle TVA ? » (fonction `quelle_tva`)

1. Dressing ou bibliothèque ? → **20 %** (TVA-NEUF-AGENC-06)
2. Logement de 2 ans ou moins, ou local commercial ? → **20 %**
3. Le produit est-il assez isolant pour sa règle RGE ? → **5,5 %** (la règle RGE de sa catégorie)
4. Sinon → **10 %** (TVA-RENO-STD-05)

Chaque réponse rend aussi le **chemin** suivi dans le graphe et la **source** (article du CGI, arrêté) : c'est ce qui permet au copilote de citer sa source.

## L'exemple Gaudin (note de chantier n°1)

« baie 240 alu, dépose ok, maison 1978 → TVA réduite normalement »

- Produit trouvé : **KL-BAIE-ALU-02**
- TVA : **5,5 %**, règle **RGE-BAIE-02**, car Uw 1,40 ≤ 1,40 et la maison a 48 ans
- Dépose de l'ancienne baie bois : **+25 %** de temps de pose (MAJ-CHNT-DEPOSE-07), 4,5 h → 5,6 h
- Ligne : 1 470 € fourniture + 309,38 € pose = **1 779,38 € HT**, 1 877,25 € TTC
- **Alerte** : l'accord K-Line (-8 %) expire dans 17 jours

À noter pour la vidéo : la slide de démo du kick-off parle de « Uw 1,2 ≤ 1,30, règle RGE-FEN-01 » pour cette baie. D'après le référentiel, une baie suit la règle des **baies** (RGE-BAIE-02, seuil 1,40) et son Uw est 1,40. Le graphe donne la bonne règle, et le test le prouve.

## Les pièges trouvés dans le référentiel (couverts par les tests)

- **Volet solaire VR-SOLAIRE-BUB-08** : Delta R = 0,22, mais la règle exige **strictement plus** de 0,22 → pas RGE → 10 %.
- **Millet** : accord expiré le 30/06/2026 → pas de remise, alerte.
- Les portes ont un **Ud** et les volets un **Delta R**, rangés dans la colonne « Coef_Uw » de l'Excel.
- La règle RGE-FEN-01 demande aussi **Sw ≥ 0,3** : l'Excel ne donne pas le Sw, il faudra le vérifier.
- « baie 240 » : la baie du catalogue fait 215 cm. Sur-mesure à chiffrer par Bruno.
- Les **produits de Bruno** n'ont ni Uw, ni temps de pose : le graphe donne 10 % et ne chiffre pas la pose, et il le dit dans `points_a_verifier` au lieu d'inventer.
- Les fournisseurs de Bruno (FenêtrAlu, Kpro, Menuiz'Ouest) n'ont **pas d'accord**. Le lien entre Kpro et K-Line n'est pas prouvé : on ne le suppose pas.

## Comment l'utiliser

```bash
pip install -r requirements.txt
python construire_graphe.py     # construit le graphe -> graphe.json + graphe_neo4j.cypher
python dessiner_graphe.py       # dessin -> graphe.png
python -m pytest -v             # 31 tests, dont l'exemple Gaudin
```

Dans Python (ou dans l'API FastAPI) :

```python
from construire_graphe import construire_graphe
import requetes as q

G = construire_graphe()
q.quelle_tva(G, "KL-BAIE-ALU-02", annee_construction=1978)
q.ligne_pre_devis(G, "KL-BAIE-ALU-02", 1, 1978, ["depose_totale"])

# Le logement peut aussi être décrit comme dans le SQL, ou pas du tout :
q.quelle_tva(G, "PVC-FEN-CONF-04", logement_plus_2_ans=True)
q.quelle_tva(G, "PVC-FEN-CONF-04")  # âge inconnu : « plus de 2 ans » supposé, dans points_a_verifier
q.alertes(G)
```

## Les fichiers

| Fichier | Rôle |
|---|---|
| `construire_graphe.py` | Lit les CSV de `data/clean/graphe/` et fabrique le graphe |
| `requetes.py` | Les questions : TVA, accord, majorations, ligne de pré-devis, alertes |
| `dessiner_graphe.py` | Fait l'image `graphe.png` |
| `tests/test_graphe.py` | 26 tests qu’on peut rejouer (+ 5 dans `tests/test_controles.py`) |
| `graphe.json` | Le graphe enregistré, pour l'API et le front |
| `graphe_neo4j.cypher` | Le même graphe pour Neo4j (bonus) |

## La suite

- Étape 4 : ajouter Client, Chantier, Ouvrage, Facture (quand les données SQL du camarade P1 sont prêtes).
- Brancher `requetes.py` dans l'API FastAPI (des routes comme `/tva`, `/alertes`).

## Contrôles croisés avec les données de Bruno (`controles.py`)

Les clients, chantiers, devis et poses restent dans la base SQL de P1 (contrat §1).
`controles.py` les lit dans `data/clean/` et les compare aux règles et accords du graphe.
Chaque contrôle renvoie des alertes au format de `GET /api/alertes`, avec en plus `sources` (règles ou accords cités).

| Contrôle | Quand il alerte | Aujourd'hui |
|---|---|---|
| `tva_reduite_sans_preuve` | devis à 5,5 % avec un logement de 2 ans ou moins, ou un produit sans droit au 5,5 % (urgent) ; ou sans preuve d'âge du logement ou de performance du produit (attention) | 38 devis : aucun chantier n'a d'année de construction |
| `accord_oublie` | ligne de devis d'un fournisseur sous accord actif à la date du devis, sans `accord_id` | 0 : `lignes_devis.csv` est encore vide |
| `pose_depassee` | heures réelles > heures prévues + 25 % (urgent à + 50 %) | 23 poses |

```bash
python graphe/controles.py      # résumé à l'écran
```
Depuis l'API : `from graphe import controles` puis `controles.toutes(graphe())`.
