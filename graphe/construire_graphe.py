"""
Construire le graphe de connaissances des Ateliers Michel.

Idée simple : on lit le référentiel Excel de Bruno (produits, règles, accords)
et on transforme chaque ligne en "points" (les nœuds) reliés par des "flèches"
(les relations). Ensuite on peut poser des questions en suivant les flèches.

Lancer :  python construire_graphe.py
Résultat : graphe.json (pour l'API et le front) + un résumé à l'écran.
"""

import json
import re
from pathlib import Path

import networkx as nx
import openpyxl

DOSSIER = Path(__file__).parent
EXCEL = DOSSIER / "donnees" / "referentiels-ateliers-michel.xlsx"


# ---------------------------------------------------------------------------
# 1. Petits outils pour nettoyer les nombres "à la française" du fichier Excel
#    "1 470,00 €" -> 1470.0   "4,5 h" -> 4.5   "5,5%" -> 5.5   "1,40" -> 1.4
# ---------------------------------------------------------------------------
def nombre(texte):
    if texte is None:
        return None
    if isinstance(texte, (int, float)):
        return float(texte)
    propre = re.sub(r"[^0-9,.\-]", "", str(texte)).replace(",", ".")
    return float(propre) if propre else None


# ---------------------------------------------------------------------------
# 2. La connaissance de Bruno qui n'est écrite nulle part dans l'Excel :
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
}
CATEGORIES_AGENCEMENT = {"Agencement sur mesure"}  # toujours TVA 20 %

# Pour chaque règle RGE : quelle mesure on compare, et comment.
#   "<="  : la valeur du produit doit être inférieure ou égale au seuil
#   ">"   : la valeur du produit doit être strictement supérieure au seuil
SEUILS_RGE = {
    "RGE-FEN-01":   {"grandeur": "Uw",      "comparaison": "<=", "seuil": 1.30},
    "RGE-BAIE-02":  {"grandeur": "Uw",      "comparaison": "<=", "seuil": 1.40},
    "RGE-PORTE-03": {"grandeur": "Ud",      "comparaison": "<=", "seuil": 1.40},
    "RGE-VOLET-04": {"grandeur": "Delta R", "comparaison": ">",  "seuil": 0.22},
}

# Les règles de majoration s'appliquent à un CHANTIER (pas à un produit).
CONDITION_DE_MAJORATION = {
    "MAJ-CHNT-DEPOSE-07": "depose_totale",
    "MAJ-CHNT-ACCES-08": "etage_sans_ascenseur",
    "MAJ-CHNT-CENTRE-09": "hyper_centre",
}


def lire_feuille(classeur, nom):
    """Renvoie la feuille sous forme de liste de dictionnaires {colonne: valeur}."""
    lignes = list(classeur[nom].iter_rows(values_only=True))
    entetes = lignes[0]
    return [dict(zip(entetes, l)) for l in lignes[1:] if any(l)]


# ---------------------------------------------------------------------------
# 3. Construction du graphe
# ---------------------------------------------------------------------------
def construire_graphe(chemin_excel=EXCEL):
    G = nx.MultiDiGraph(nom="Graphe de connaissances - Ateliers Michel")
    classeur = openpyxl.load_workbook(chemin_excel, data_only=True)

    # --- Les taux de TVA (3 nœuds) -----------------------------------------
    for taux in (5.5, 10.0, 20.0):
        G.add_node(f"tva:{taux}", type="TauxTVA", taux=taux, label=f"TVA {taux:g} %")

    # --- Les règles RGE / TVA / majorations --------------------------------
    for r in lire_feuille(classeur, "Regles_RGE_2026"):
        code = r["Code_Regle"]
        noeud = f"regle:{code}"
        if code in CONDITION_DE_MAJORATION:
            sorte = "majoration"
        elif code.startswith("RGE"):
            sorte = "rge"
        else:
            sorte = "tva"
        G.add_node(
            noeud,
            type="Regle",
            code=code,
            sorte=sorte,
            label=code,
            categorie=r["Categorie_Regle"],
            condition=r["Condition_Declenchement"],
            seuil_texte=r["Seuil_Technique_Uw"],
            majoration_pose_pct=nombre(r["Majoration_Temps_Pose_Pct"]),
            mention_devis=r["Mention_Obligatoire_Devis"],
            source=r["Source_Reglementaire"],
            **SEUILS_RGE.get(code, {}),
        )
        if sorte == "majoration":
            G.nodes[noeud]["declencheur"] = CONDITION_DE_MAJORATION[code]
        else:
            # Une règle RGE ou TVA "donne droit" à un taux de TVA.
            G.add_edge(noeud, f"tva:{nombre(r['Taux_TVA_Applicable'])}", type="DONNE_TAUX")

    # --- Les accords fournisseurs ------------------------------------------
    for a in lire_feuille(classeur, "Accords_Fournisseurs"):
        f = a["Fournisseur"]
        G.add_node(f"fournisseur:{f}", type="Fournisseur", label=f)
        G.add_node(
            f"accord:{f}",
            type="Accord",
            label=f"Accord {f}",
            actif=(str(a["Accord_Actif"]).strip().lower() == "oui"),
            remise_pct=nombre(a["Remise_Negociee_Pct"]),
            date_fin=str(a["Date_Fin_Accord"])[:10],
            note=a["Note"],
        )
        G.add_edge(f"fournisseur:{f}", f"accord:{f}", type="A_UN_ACCORD")

    # --- Les produits ------------------------------------------------------
    for p in lire_feuille(classeur, "Grille_Tarifs_Fournisseurs"):
        ref = p["Ref_Produit"]
        cat = p["Categorie"]
        fourn = p["Fournisseur"]
        G.add_node(
            f"produit:{ref}",
            type="Produit",
            ref=ref,
            label=ref,
            designation=p["Designation"],
            dimensions=p["Dimensions_Standard"],
            prix_achat_ht=nombre(p["Prix_Achat_HT"]),
            coef_marge=nombre(p["Coefficient_Marge"]),
            prix_vente_ht=nombre(p["Prix_Vente_Base_HT"]),
            temps_pose_h=nombre(p["Temps_Pose_Heures"]),
            taux_horaire_ht=nombre(p["Taux_Horaire_Pose_HT"]),
            # Dans l'Excel la colonne s'appelle Coef_Uw, mais pour les portes
            # c'est un Ud et pour les volets un Delta R : on garde la valeur.
            performance=nombre(p["Coef_Uw_Thermique"]),
            source=p["Source_Catalogue"],
        )
        # Catégorie
        G.add_node(f"categorie:{cat}", type="Categorie", label=cat)
        G.add_edge(f"produit:{ref}", f"categorie:{cat}", type="EST_UN")
        # Fournisseur (certains n'ont pas d'accord : on crée le nœud s'il manque)
        if f"fournisseur:{fourn}" not in G:
            G.add_node(f"fournisseur:{fourn}", type="Fournisseur", label=fourn)
        G.add_edge(f"produit:{ref}", f"fournisseur:{fourn}", type="FOURNI_PAR")

    # --- Les liens Catégorie -> Règle (la connaissance de Bruno) -----------
    for cat, code in CATEGORIE_VERS_REGLE_RGE.items():
        G.add_edge(f"categorie:{cat}", f"regle:{code}", type="PEUT_BENEFICIER_DE")
        G.add_edge(f"categorie:{cat}", "regle:TVA-RENO-STD-05", type="SINON")
    for cat in CATEGORIES_AGENCEMENT:
        G.add_edge(f"categorie:{cat}", "regle:TVA-NEUF-AGENC-06", type="SOUMISE_A")

    return G


# ---------------------------------------------------------------------------
# 4. Sauvegarde (pour l'API FastAPI et le front)
# ---------------------------------------------------------------------------
def sauver_json(G, chemin=DOSSIER / "graphe.json"):
    donnees = nx.node_link_data(G, edges="liens")
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


def charger_json(chemin=DOSSIER / "graphe.json"):
    donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    return nx.node_link_graph(donnees, edges="liens")


def exporter_cypher(G, chemin=DOSSIER / "graphe_neo4j.cypher"):
    """Bonus : le même graphe en langage Cypher, à coller dans Neo4j si besoin."""
    def val(v):
        return json.dumps(v, ensure_ascii=False)

    lignes = []
    for n, d in G.nodes(data=True):
        props = ", ".join(f"`{k}`: {val(v)}" for k, v in d.items() if k != "type" and v is not None)
        lignes.append(f"CREATE (:{d['type']} {{id: {val(n)}, {props}}});")
    for a, b, d in G.edges(data=True):
        lignes.append(
            f"MATCH (a {{id: {val(a)}}}), (b {{id: {val(b)}}}) CREATE (a)-[:{d['type']}]->(b);"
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
