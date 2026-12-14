"""Tests du graphe. Lancer depuis le dossier graphe/ :  python -m pytest -v"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from construire_graphe import construire_graphe  # noqa: E402
import requetes as q  # noqa: E402

AUJOURDHUI = date(2026, 12, 14)  # lundi du hackathon : les tests rejouent toujours pareil


@pytest.fixture(scope="module")
def G():
    return construire_graphe()


def test_le_referentiel_est_bien_charge(G):
    types = [d["type"] for _, d in G.nodes(data=True)]
    assert types.count("Produit") == 14
    assert types.count("Regle") == 9
    assert types.count("Accord") == 5


# --- L'exemple de la note Gaudin -------------------------------------------
# "baie 240 alu ... dépose ok ... maison 1978 -> tva réduite normalement"
def test_gaudin_on_trouve_la_baie_alu(G):
    assert q.chercher_produits(G, "baie", "alu")[0] == "KL-BAIE-ALU-02"


def test_gaudin_baie_tva_reduite(G):
    tva = q.quelle_tva(G, "KL-BAIE-ALU-02", annee_construction=1978)
    assert tva["taux"] == 5.5
    assert tva["regle"] == "RGE-BAIE-02"  # Uw 1,40 <= 1,40


def test_gaudin_fenetre_cuisine_pvc(G):
    assert q.quelle_tva(G, "PVC-FEN-CONF-04", 1978)["regle"] == "RGE-FEN-01"


def test_gaudin_volets_electriques(G):
    assert q.quelle_tva(G, "VR-ELEC-SOMFY-09", 1978)["taux"] == 5.5


def test_gaudin_depose_ajoute_25_pourcent_de_pose(G):
    ligne = q.ligne_pre_devis(G, "KL-BAIE-ALU-02", 1, 1978, ["depose_totale"], aujourd_hui=AUJOURDHUI)
    assert ligne["heures_pose_unitaire"] == pytest.approx(4.5 * 1.25, abs=0.01)
    assert "MAJ-CHNT-DEPOSE-07" in ligne["sources"]


def test_gaudin_accord_kline_expire_bientot(G):
    assert q.accord_du_produit(G, "KL-BAIE-ALU-02", AUJOURDHUI)["statut"] == "expire bientôt"


# --- Les pièges du référentiel ---------------------------------------------
def test_volet_solaire_delta_r_pile_au_seuil_pas_rge(G):
    # Delta R = 0,22 alors que la règle exige STRICTEMENT plus de 0,22
    assert q.quelle_tva(G, "VR-SOLAIRE-BUB-08", 1978)["taux"] == 10.0


def test_dressing_toujours_20(G):
    assert q.quelle_tva(G, "AGENC-DRESSING-10", 1978)["taux"] == 20.0


def test_logement_neuf_20(G):
    assert q.quelle_tva(G, "PVC-FEN-CONF-04", 2025)["taux"] == 20.0


def test_local_commercial_20(G):  # note Tilleuls : local commercial au RDC
    assert q.quelle_tva(G, "KL-FEN-ALU-01", 1990, usage="commerce")["taux"] == 20.0


def test_millet_accord_expire(G):
    s = q.accord_du_produit(G, "BOIS-FEN-MELEZE-13", AUJOURDHUI)
    assert s["statut"] == "expiré" and s["remise_pct"] == 0


def test_etage_sans_ascenseur_pasquier(G):
    assert q.majorations(G, ["etage_sans_ascenseur"])[0]["pct"] == 15.0


def test_alertes(G):
    fournisseurs = {a["fournisseur"]: a["statut"] for a in q.alertes(G, AUJOURDHUI)}
    assert fournisseurs["Millet Portes & Fenêtres"] == "expiré"
    assert fournisseurs["K-Line"] == "expire bientôt"
