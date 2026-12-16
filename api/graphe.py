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

import logging
from functools import lru_cache

# graphe/ est un paquet : on l'importe par son nom complet, sans toucher à
# sys.path (pas de risque de prendre un autre requetes.py).
from graphe import requetes
from graphe.construire_graphe import construire_graphe

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def graphe():
    """Le graphe, construit au premier appel puis gardé en mémoire."""
    return construire_graphe()


def etat():
    """Pour /api/sante : "ok" si le graphe se construit, sinon "erreur"."""
    try:
        G = graphe()
    except Exception:  # CSV absent ou illisible : l'API reste debout
        log.exception("Le graphe de connaissances ne se construit pas")
        return "erreur"
    return "ok" if G.number_of_nodes() else "erreur"
