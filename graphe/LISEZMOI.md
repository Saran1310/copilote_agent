# Le graphe de connaissances des Ateliers Michel

## C'est quoi, un graphe ? (en une phrase)

Des **points** (les choses : un produit, un fournisseur, une règle) reliés par des **flèches** (les liens : « est fourni par », « peut bénéficier de »). Pour répondre à une question, on **suit les flèches**.

## Pourquoi networkx (et pas Neo4j) ?

- **networkx** est une simple bibliothèque Python. Pas de serveur à installer, pas de mot de passe, pas de compte cloud. Le camarade de l'API (FastAPI) peut l'importer en une ligne, et ça se déploie partout.
- Le graphe est petit (44 points, 52 flèches) : pas besoin d'une base de données lourde.
- Si le prof veut voir du Neo4j, le fichier `graphe_neo4j.cypher` contient **le même graphe** en langage Neo4j : on le colle dans Neo4j et c'est fini.

## Le modèle : 6 sortes de points

| Point | Combien | Exemple |
|---|---|---|
| Produit | 14 | KL-BAIE-ALU-02 (baie coulissante alu, Uw 1,40) |
| Catégorie | 7 | Baies Vitrées |
| Fournisseur | 6 | K-Line |
| Accord | 5 | Accord K-Line : -8 %, jusqu'au 31/12/2026 |
| Règle | 9 | RGE-BAIE-02 : baie avec Uw ≤ 1,40 |
| Taux TVA | 3 | 5,5 %, 10 %, 20 % |

## Les flèches (les relations)

```
Accord ◄─A_UN_ACCORD── Fournisseur ◄─FOURNI_PAR── Produit ──EST_UN──► Catégorie
                                                                         │
                                       PEUT_BENEFICIER_DE (si assez isolant)
                                       SINON (sinon)
                                       SOUMISE_A (agencement)
                                                                         ▼
                                                                       Règle ──DONNE_TAUX──► Taux TVA
```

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

## Comment l'utiliser

```bash
pip install -r requirements.txt
python construire_graphe.py     # construit le graphe -> graphe.json + graphe_neo4j.cypher
python dessiner_graphe.py       # dessin -> graphe.png
python -m pytest -v             # 14 tests, dont l'exemple Gaudin
```

Dans Python (ou dans l'API FastAPI) :

```python
from construire_graphe import construire_graphe
import requetes as q

G = construire_graphe()
q.quelle_tva(G, "KL-BAIE-ALU-02", annee_construction=1978)
q.ligne_pre_devis(G, "KL-BAIE-ALU-02", 1, 1978, ["depose_totale"])
q.alertes(G)
```

## Les fichiers

| Fichier | Rôle |
|---|---|
| `construire_graphe.py` | Lit l'Excel et fabrique le graphe |
| `requetes.py` | Les questions : TVA, accord, majorations, ligne de pré-devis, alertes |
| `dessiner_graphe.py` | Fait l'image `graphe.png` |
| `tests/test_graphe.py` | 14 tests qu'on peut rejouer |
| `graphe.json` | Le graphe enregistré, pour l'API et le front |
| `graphe_neo4j.cypher` | Le même graphe pour Neo4j (bonus) |

## La suite

- Étape 4 : ajouter Client, Chantier, Ouvrage, Facture (quand les données SQL du camarade P1 sont prêtes).
- Brancher `requetes.py` dans l'API FastAPI (des routes comme `/tva`, `/alertes`).
