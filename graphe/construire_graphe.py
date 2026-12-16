"""
Construire le graphe de connaissances des Ateliers Michel.

Idée simple : on lit les CSV propres préparés par P1 (data/clean/graphe/ :
produits, fournisseurs, règles, accords) et on transforme chaque ligne en
"points" (les nœuds) reliés par des "flèches" (les relations). Ensuite on peut
poser des questions en suivant les flèches.

Les noms suivent docs/contrats.md (section 3) : Produit.ref, Fournisseur.id
(KLINE…), Accord.id (ACC-KLINE…), Regle.id (RGE-FEN-01…).

Lancer :  python construire_graphe.py
Résultat : graphe.json (pour l'API et le front) + un résumé à l'écran.
"""

import csv
import json
from pathlib import Path

import networkx as nx

DOSSIER = Path(__file__).parent
CSV_GRAPHE = DOSSIER.parent / "data" / "clean" / "graphe"


# ---------------------------------------------------------------------------
# 1. Lire un CSV de P1 : une liste de dictionnaires {colonne: valeur}
#    Les cases vides deviennent None, les nombres deviennent des float.
# ---------------------------------------------------------------------------
def nombre(texte):
    if texte is None or str(texte).strip() == "":
        return None
    return float(texte)


def texte(valeur):
    return valeur if valeur not in (None, "") else None


def lire_csv(dossier, nom):
    with open(Path(dossier) / f"{nom}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# 2. La connaissance de Bruno qui n'est écrite nulle part dans les données :
#    quelle catégorie de produit est concernée par quelle règle.
#    (C'est exactement ce que Bruno a "dans sa tête" : on l'écrit noir sur blanc.)
# ---------------------------------------------------------------------------
CATEGORIE_VERS_REGLE_RGE = {
    "Fenêtres Alu": "RGE-FEN-01",
    "Fenêtres PVC": "RGE-FEN-01",
    "Fenêtres Bois": "RGE-FEN-01",
    "Baies Vitrées": "RGE-BAIE-02",
    "Portes d'entrée": "RGE-PORTE-03",
    "Volets Roulants": "RGE-VOLET-04",
    "Volets Battants": "RGE-VOLET-04",  # la règle couvre « battants ou roulants »
}
CATEGORIES_AGENCEMENT = {"Agencement sur mesure"}  # toujours TVA 20 %

# Les 8 produits de Bruno n'ont pas de catégorie dans les données :
# on la déduit de leur nom (c'est évident, et nécessaire pour la TVA).
CATEGORIE_PRODUITS_BRUNO = {
    "FEN-PVC-2V": "Fenêtres PVC",
    "FEN-ALU-1V": "Fenêtres Alu",
    "FEN-BOIS-2V": "Fenêtres Bois",
    "BAIE-ALU-240": "Baies Vitrées",
    "PF-PVC": "Fenêtres PVC",
    "PE-ALU": "Portes d'entrée",
    "VR-ELEC": "Volets Roulants",
    "VB-BOIS": "Volets Battants",
}

# Produit de Bruno -> produit du référentiel, seulement quand c'est évident
# (même type, même matériau, même nombre de vantaux). Contrat §3 : EQUIVALENT_A.
# Pas d'équivalent sûr : FEN-ALU-1V (le référentiel n'a qu'un 2 vantaux),
# BAIE-ALU-240 (240 cm contre 215 cm), FEN-BOIS-2V (chêne ou mélèze ?), VB-BOIS.
EQUIVALENTS = {
    "FEN-PVC-2V": "PVC-FEN-CONF-04",
    "PF-PVC": "PVC-PORTE-FEN-05",
    "PE-ALU": "KL-PORTE-ALU-03",
    "VR-ELEC": "VR-ELEC-SOMFY-09",
}

# Pour chaque règle RGE : quelle mesure on compare, et comment.
#   "<="  : la valeur du produit doit être inférieure ou égale au seuil
#   ">"   : la valeur du produit doit être strictement supérieure au seuil
SEUILS_RGE = {
    "RGE-FEN-01":   {"grandeur": "Uw",      "comparaison": "<=", "seuil_valeur": 1.30},
    "RGE-BAIE-02":  {"grandeur": "Uw",      "comparaison": "<=", "seuil_valeur": 1.40},
    "RGE-PORTE-03": {"grandeur": "Ud",      "comparaison": "<=", "seuil_valeur": 1.40},
    "RGE-VOLET-04": {"grandeur": "Delta R", "comparaison": ">",  "seuil_valeur": 0.22},
}

# Contrat §3 : age_min_logement et travaux_energetiques sont remplis par P2
# à partir de la condition de chaque règle.
#   - RGE et TVA 10 % : logement de plus de 2 ans.
#   - RGE-VOLET-04 : la condition ne le dit pas, mais la TVA à 5,5 %
#     (art. 278-0 bis A du CGI) l'exige comme pour les autres règles RGE.
#   - TVA 20 % : logement de moins de 2 ans (pas d'âge minimum).
#   - Majorations : elles concernent le chantier, pas la TVA.
CONDITIONS_REGLES = {
    "RGE-FEN-01":         {"age_min_logement": 2, "travaux_energetiques": True},
    "RGE-BAIE-02":        {"age_min_logement": 2, "travaux_energetiques": True},
    "RGE-PORTE-03":       {"age_min_logement": 2, "travaux_energetiques": True},
    "RGE-VOLET-04":       {"age_min_logement": 2, "travaux_energetiques": True},
    "TVA-RENO-STD-05":    {"age_min_logement": 2, "travaux_energetiques": False},
    "TVA-NEUF-AGENC-06":  {"age_min_logement": None, "travaux_energetiques": False},
    "MAJ-CHNT-DEPOSE-07": {"age_min_logement": None, "travaux_energetiques": None},
    "MAJ-CHNT-ACCES-08":  {"age_min_logement": None, "travaux_energetiques": None},
    "MAJ-CHNT-CENTRE-09": {"age_min_logement": None, "travaux_energetiques": None},
}

# Les règles de majoration s'appliquent à un CHANTIER (pas à un produit).
# Les noms des déclencheurs sont ceux des colonnes de la table SQL chantiers.
CONDITION_DE_MAJORATION = {
    "MAJ-CHNT-DEPOSE-07": "depose_totale",
    "MAJ-CHNT-ACCES-08": "etage_sans_ascenseur",
    "MAJ-CHNT-CENTRE-09": "hyper_centre_abf",
}


# ---------------------------------------------------------------------------
# 3. Construction du graphe
# ---------------------------------------------------------------------------
def construire_graphe(dossier_csv=CSV_GRAPHE):
    G = nx.MultiDiGraph(nom="Graphe de connaissances - Ateliers Michel")

    # --- Les taux de TVA (3 nœuds) -----------------------------------------
    for taux in (5.5, 10.0, 20.0):
        G.add_node(f"tva:{taux}", type="TauxTVA", taux=taux, label=f"TVA {taux:g} %")

    # --- Les règles RGE / TVA / majorations --------------------------------
    # Dans networkx, l'attribut "type" donne le label du nœud (Regle, Produit…) :
    # le type de règle du contrat (RGE, TVA, MAJORATION) est donc dans "type_regle".
    for r in lire_csv(dossier_csv, "regles"):
        code = r["id"]
        noeud = f"regle:{code}"
        G.add_node(
            noeud,
            type="Regle",
            id=code,
            label=code,
            type_regle=r["type"],
            libelle=r["libelle"],
            condition=r["condition"],
            seuil=texte(r["seuil"]),
            taux_tva=nombre(r["taux_tva"]),
            majoration_pct=nombre(r["majoration_pct"]) or 0.0,
            mention_obligatoire=r["mention_obligatoire"],
            source=r["source"],
            **CONDITIONS_REGLES.get(code, {}),
            **SEUILS_RGE.get(code, {}),
        )
        if r["type"] == "MAJORATION":
            G.nodes[noeud]["declencheur"] = CONDITION_DE_MAJORATION[code]
        else:
            # Une règle RGE ou TVA "donne droit" à un taux de TVA.
            # (Les majorations portent aussi un taux dans le référentiel, mais il
            # n'a pas de sens pour elles : P1 l'a signalé en anomalie.)
            G.add_edge(noeud, f"tva:{nombre(r['taux_tva'])}", type="DONNE_TAUX")

    # --- Les fournisseurs --------------------------------------------------
    for f in lire_csv(dossier_csv, "fournisseurs"):
        G.add_node(f"fournisseur:{f['id']}", type="Fournisseur", id=f["id"],
                   label=f["nom"], nom=f["nom"], catalogue=f["catalogue"])

    # --- Les accords fournisseurs ------------------------------------------
    for a in lire_csv(dossier_csv, "accords"):
        G.add_node(
            f"accord:{a['id']}",
            type="Accord",
            id=a["id"],
            label=a["id"],
            actif=(a["actif"].strip().lower() == "true"),
            remise_pct=nombre(a["remise_pct"]) or 0.0,
            date_fin=a["date_fin"],
            note=texte(a["note"]),
        )
        G.add_edge(f"fournisseur:{a['fournisseur_id']}", f"accord:{a['id']}", type="ACCORDE")

    # --- Les produits (14 du référentiel + 8 de Bruno) ---------------------
    for p in lire_csv(dossier_csv, "produits"):
        ref = p["ref"]
        cat = texte(p["categorie"]) or CATEGORIE_PRODUITS_BRUNO.get(ref)
        G.add_node(
            f"produit:{ref}",
            type="Produit",
            ref=ref,
            label=ref,
            nom=p["nom"],
            categorie=cat,
            dimensions_standard=texte(p["dimensions_standard"]),
            prix_achat_ht=nombre(p["prix_achat_ht"]),
            coef_marge=nombre(p["coef_marge"]),
            prix_vente_ht=nombre(p["prix_vente_ht"]),
            temps_pose_h=nombre(p["temps_pose_h"]),
            taux_horaire_pose_ht=nombre(p["taux_horaire_pose_ht"]),
            # Uw pour fenêtres et baies, Ud pour les portes, Delta R pour les volets.
            coef_thermique=nombre(p["coef_thermique"]),
            source=texte(p["source"]),
            catalogue=p["catalogue"],
        )
        G.add_edge(f"fournisseur:{p['fournisseur_id']}", f"produit:{ref}", type="FOURNIT")
        if cat:
            G.add_node(f"categorie:{cat}", type="Categorie", label=cat)
            G.add_edge(f"produit:{ref}", f"categorie:{cat}", type="EST_UN")

    # --- Les liens Catégorie -> Règle (la connaissance de Bruno) -----------
    for cat, code in CATEGORIE_VERS_REGLE_RGE.items():
        G.add_edge(f"categorie:{cat}", f"regle:{code}", type="PEUT_BENEFICIER_DE")
        G.add_edge(f"categorie:{cat}", "regle:TVA-RENO-STD-05", type="SINON")
    for cat in CATEGORIES_AGENCEMENT:
        G.add_edge(f"categorie:{cat}", "regle:TVA-NEUF-AGENC-06", type="SOUMISE_A")

    # --- Contrat §3 : (Regle)-[:S_APPLIQUE_A]->(Produit) --------------------
    # Raccourci direct, déduit des liens par catégorie, pour Neo4j et le RAG.
    for n, d in list(G.nodes(data=True)):
        if d["type"] != "Produit" or not d["categorie"]:
            continue
        cat = f"categorie:{d['categorie']}"
        for _, regle, l in G.out_edges(cat, data=True):
            G.add_edge(regle, n, type="S_APPLIQUE_A")

    # --- Contrat §3 : (Produit bruno)-[:EQUIVALENT_A]->(Produit référentiel)
    for bruno, ref in EQUIVALENTS.items():
        G.add_edge(f"produit:{bruno}", f"produit:{ref}", type="EQUIVALENT_A")

    return G


# ---------------------------------------------------------------------------
# 4. Sauvegarde (pour l'API FastAPI et le front)
# ---------------------------------------------------------------------------
def sauver_json(G, chemin=DOSSIER / "graphe.json"):
    # name="cle" : la clé interne du nœud part dans "cle", pour ne pas écraser
    # le champ "id" du contrat (ACC-KLINE, RGE-FEN-01...).
    donnees = nx.node_link_data(G, edges="liens", name="cle")
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


def charger_json(chemin=DOSSIER / "graphe.json"):
    donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    return nx.node_link_graph(donnees, edges="liens", name="cle")


def exporter_cypher(G, chemin=DOSSIER / "graphe_neo4j.cypher"):
    """Bonus : le même graphe en langage Cypher, à coller dans Neo4j si besoin.

    Chaque nœud garde sa clé du contrat (ref, id) ; `cle` est la clé interne
    du graphe networkx (ex. "produit:KL-FEN-ALU-01"), unique pour tous les nœuds.
    """
    def val(v):
        return json.dumps(v, ensure_ascii=False)

    # Dans networkx, "type" sert au label du nœud. Dans Neo4j, le label est à part :
    # le type de règle reprend donc son nom du contrat, `type` (RGE, TVA, MAJORATION).
    renommer = {"type_regle": "type"}
    lignes = []
    for n, d in G.nodes(data=True):
        props = ", ".join(f"`{renommer.get(k, k)}`: {val(v)}" for k, v in d.items()
                          if k != "type" and v is not None)
        lignes.append(f"CREATE (:{d['type']} {{cle: {val(n)}, {props}}});")
    for a, b, d in G.edges(data=True):
        lignes.append(
            f"MATCH (a {{cle: {val(a)}}}), (b {{cle: {val(b)}}}) CREATE (a)-[:{d['type']}]->(b);"
        )
    chemin.write_text("\n".join(lignes), encoding="utf-8")
    return chemin


if __name__ == "__main__":
    G = construire_graphe()
    print(f"Graphe construit : {G.number_of_nodes()} nœuds, {G.number_of_edges()} relations")
    compte = {}
    for _, d in G.nodes(data=True):
        compte[d["type"]] = compte.get(d["type"], 0) + 1
    for t, n in sorted(compte.items()):
        print(f"  - {t:12s} {n}")
    print("Sauvé dans", sauver_json(G).name)
    print("Export Neo4j dans", exporter_cypher(G).name)
