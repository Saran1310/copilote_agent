"""Tests du graphe. Lancer depuis le dossier graphe/ :  python -m pytest -v"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from construire_graphe import charger_json, construire_graphe, sauver_json  # noqa: E402
import requetes as q  # noqa: E402

AUJOURDHUI = date(2026, 12, 14)  # lundi du hackathon : les tests rejouent toujours pareil


@pytest.fixture(scope="module")
def G():
    return construire_graphe()


def test_les_csv_de_p1_sont_bien_charges(G):
    types = [d["type"] for _, d in G.nodes(data=True)]
    assert types.count("Produit") == 22  # 14 du référentiel + 8 de Bruno
    assert types.count("Fournisseur") == 9
    assert types.count("Regle") == 9
    assert types.count("Accord") == 5
    catalogues = [d["catalogue"] for _, d in G.nodes(data=True) if d["type"] == "Produit"]
    assert catalogues.count("bruno") == 8


# --- Les noms du contrat (docs/contrats.md §1 et §3) -----------------------
def test_ids_du_contrat(G):
    assert G.nodes["fournisseur:KLINE"]["nom"] == "K-Line"
    assert G.nodes["accord:ACC-KLINE"]["remise_pct"] == 8.0
    assert ("fournisseur:KLINE", "accord:ACC-KLINE") in G.edges()
    assert ("fournisseur:KLINE", "produit:KL-BAIE-ALU-02") in G.edges()  # FOURNIT


def test_regles_conditions_remplies_par_p2(G):
    r = G.nodes["regle:RGE-FEN-01"]
    assert r["type_regle"] == "RGE"
    assert r["age_min_logement"] == 2 and r["travaux_energetiques"] is True
    assert G.nodes["regle:TVA-RENO-STD-05"]["travaux_energetiques"] is False


def test_s_applique_a(G):
    regles = {a for a, _, d in G.in_edges("produit:KL-BAIE-ALU-02", data=True)
              if d["type"] == "S_APPLIQUE_A"}
    assert regles == {"regle:RGE-BAIE-02", "regle:TVA-RENO-STD-05"}


# --- Les 8 produits de Bruno -----------------------------------------------
def test_produit_bruno_equivalent(G):
    assert q.equivalent_referentiel(G, "FEN-PVC-2V") == "PVC-FEN-CONF-04"
    assert q.equivalent_referentiel(G, "BAIE-ALU-240") is None  # 240 cm contre 215 cm


def test_produit_bruno_fournisseur_sans_accord(G):
    s = q.accord_du_produit(G, "BAIE-ALU-240", AUJOURDHUI)
    assert s["fournisseur_id"] == "KPRO" and s["statut"] == "aucun accord"


def test_produit_bruno_tva_a_verifier(G):
    # Pas de Uw pour les produits de Bruno : 10 %, et on le signale au lieu d'inventer
    tva = q.quelle_tva(G, "FEN-PVC-2V", 1978)
    assert tva["taux"] == 10.0
    assert tva["points_a_verifier"]


def test_produit_bruno_ligne_sans_pose(G):
    ligne = q.ligne_pre_devis(G, "FEN-PVC-2V", 2, 1978, aujourd_hui=AUJOURDHUI)
    assert ligne["fourniture_ht"] == 1224.0 and ligne["pose_ht"] == 0.0
    assert any("pose" in p for p in ligne["points_a_verifier"])


# --- L'exemple de la note Gaudin -------------------------------------------
# "baie 240 alu ... dépose ok ... maison 1978 -> tva réduite normalement"
def test_gaudin_on_trouve_la_baie_alu(G):
    trouves = q.chercher_produits(G, "baie", "alu")
    assert trouves[0] == "KL-BAIE-ALU-02"  # le référentiel passe en premier
    assert "BAIE-ALU-240" in trouves      # la baie de Bruno est trouvée aussi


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
    accords = {a["accord_id"]: a["statut"] for a in q.alertes(G, AUJOURDHUI)}
    assert accords["ACC-MILLETPORTESFENETRES"] == "expiré"
    assert accords["ACC-KLINE"] == "expire bientôt"
    assert len(accords) == 5  # les fournisseurs sans accord ne font pas d'alerte


# --- Le logement décrit autrement qu'avec une année (contrat §4) -----------
def test_age_inconnu_on_suppose_plus_de_2_ans(G):
    tva = q.quelle_tva(G, "PVC-FEN-CONF-04")
    assert tva["taux"] == 5.5 and tva["regle"] == "RGE-FEN-01"
    assert any("Âge du logement inconnu" in p for p in tva["points_a_verifier"])


def test_logement_plus_2_ans_comme_dans_le_sql(G):
    assert q.quelle_tva(G, "PVC-FEN-CONF-04", logement_plus_2_ans=True)["taux"] == 5.5
    assert q.quelle_tva(G, "PVC-FEN-CONF-04", logement_plus_2_ans=False)["taux"] == 20.0
    assert q.quelle_tva(G, "PVC-FEN-CONF-04", logement_plus_2_ans=True)["points_a_verifier"] == []


def test_ligne_pre_devis_age_inconnu(G):
    ligne = q.ligne_pre_devis(G, "KL-BAIE-ALU-02", 1, aujourd_hui=AUJOURDHUI)
    assert ligne["tva"]["taux"] == 5.5
    assert any("Âge du logement inconnu" in p for p in ligne["points_a_verifier"])


def test_export_neo4j_type_de_regle(G, tmp_path):
    from construire_graphe import exporter_cypher
    texte = exporter_cypher(G, tmp_path / "g.cypher").read_text(encoding="utf-8")
    assert '`type`: "RGE"' in texte and "type_regle" not in texte


# --- Le graphe rechargé depuis graphe.json marche comme l'original ---------
def test_graphe_recharge_depuis_le_json(G, tmp_path):
    G2 = charger_json(sauver_json(G, tmp_path / "graphe.json"))
    assert dict(G2.nodes(data=True)) == dict(G.nodes(data=True))
    assert G2.nodes["accord:ACC-KLINE"]["id"] == "ACC-KLINE"
    assert q.quelle_tva(G2, "KL-BAIE-ALU-02", annee_construction=1978)["regle"] == "RGE-BAIE-02"
    assert q.accord_du_produit(G2, "KL-BAIE-ALU-02", AUJOURDHUI)["statut"] == "expire bientôt"
    assert len(q.alertes(G2, AUJOURDHUI)) == 5
