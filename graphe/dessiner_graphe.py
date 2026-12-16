"""Dessine le graphe dans graphe.png (une couleur par type de nœud)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx

from construire_graphe import DOSSIER, construire_graphe

COULEURS = {"Produit": "#4C78A8", "Categorie": "#72B7B2", "Fournisseur": "#F58518",
            "Accord": "#E45756", "Regle": "#54A24B", "TauxTVA": "#B279A2"}

G = construire_graphe()
# Une colonne par type : de gauche à droite on suit les flèches.
COLONNE = {"Accord": 0, "Fournisseur": 1, "Produit": 2, "Categorie": 3, "Regle": 4, "TauxTVA": 5}
for n, d in G.nodes(data=True):
    d["colonne"] = COLONNE[d["type"]]
pos = nx.multipartite_layout(G, subset_key="colonne")
plt.figure(figsize=(18, 11))
for t, c in COULEURS.items():
    noeuds = [n for n, d in G.nodes(data=True) if d["type"] == t]
    nx.draw_networkx_nodes(G, pos, nodelist=noeuds, node_color=c, node_size=500, label=t)
# S_APPLIQUE_A est un raccourci Règle -> Produit qui double le chemin par la
# catégorie : on ne le dessine pas, sinon l'image devient illisible.
liens = [(a, b) for a, b, d in G.edges(data=True) if d["type"] != "S_APPLIQUE_A"]
nx.draw_networkx_edges(G, pos, edgelist=liens, alpha=0.3, arrows=True, arrowsize=10)
nx.draw_networkx_labels(G, pos, {n: d["label"] for n, d in G.nodes(data=True)}, font_size=8)
plt.legend(scatterpoints=1, fontsize=11, loc="upper left")
plt.title("Graphe de connaissances des Ateliers Michel", fontsize=15)
plt.axis("off")
plt.tight_layout()
plt.savefig(DOSSIER / "graphe.png", dpi=110)
print("Image : graphe.png")
