"""Accès au graphe de connaissances (P2) depuis l'API.

Le graphe est construit une seule fois, en mémoire (networkx), à partir des CSV
de P1 dans data/clean/graphe/. Pas de serveur à part : rien ne se perd au
redéploiement, le graphe se reconstruit au démarrage.

Utilisation (API ou agent de P3) :
    from api.graphe import graphe, requetes as q
    G = graphe()
    q.quelle_tva(G, "KL-BAIE-ALU-02", annee_construction=1978)
    q.ligne_pre_devis(G, "KL-BAIE-ALU-02", 1, annee_construction=1978,
                      conditions=["depose_totale"])
    q.accord_du_produit(G, "KL-BAIE-ALU-02")
    q.alertes(G)
"""

import sys
from functools import lru_cache
from pathlib import Path

# Le dossier graphe/ n'est pas un paquet Python : on l'ajoute au chemin d'import.
DOSSIER_GRAPHE = Path(__file__).resolve().parent.parent / "graphe"
if str(DOSSIER_GRAPHE) not in sys.path:
    sys.path.insert(0, str(DOSSIER_GRAPHE))

import requetes  # noqa: E402  (graphe/requetes.py)
from construire_graphe import construire_graphe  # noqa: E402


@lru_cache(maxsize=1)
def graphe():
    """Le graphe, construit au premier appel puis gardé en mémoire."""
    return construire_graphe()


def etat():
    """Pour /api/sante : "ok" si le graphe se construit, sinon "erreur"."""
    try:
        G = graphe()
    except Exception:  # CSV absent ou illisible : l'API reste debout
        return "erreur"
    return "ok" if G.number_of_nodes() else "erreur"
