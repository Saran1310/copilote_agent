"""Contrôles croisés : données de Bruno (CSV de P1) x règles du graphe."""
import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import controles as c  # noqa: E402
from construire_graphe import construire_graphe  # noqa: E402


@pytest.fixture(scope="module")
def G():
    return construire_graphe()


def ecrire(dossier, nom, lignes):
    with open(dossier / f"{nom}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)


def devis(id_, taux, chantier, statut="envoye", date_creation="2026-11-02"):
    return {"id": id_, "chantier_id": chantier, "statut": statut, "taux_tva": taux,
            "date_creation": date_creation}


def chantier(id_, annee="", plus_2_ans=""):
    return {"id": id_, "client_id": "CLI-001", "annee_construction": annee,
            "logement_plus_2_ans": plus_2_ans}


def ligne(id_, devis_id, ref, taux="5.5", accord=""):
    return {"id": id_, "devis_id": devis_id, "produit_ref": ref, "taux_tva": taux,
            "accord_id": accord}


@pytest.fixture
def donnees(tmp_path):
    ecrire(tmp_path, "chantiers", [
        chantier("CHA-ANCIEN", annee="1978"),
        chantier("CHA-NEUF", annee="2025"),
        chantier("CHA-INCONNU"),
    ])
    ecrire(tmp_path, "devis", [
        devis("D-OK", "5.5", "CHA-ANCIEN"),        # baie performante, maison de 1978
        devis("D-NEUF", "5.5", "CHA-NEUF"),        # logement neuf : 5,5 % interdit
        devis("D-SANS-AGE", "5.5", "CHA-INCONNU"),
        devis("D-REFUSE", "5.5", "CHA-INCONNU", statut="refuse"),
        devis("D-10", "10.0", "CHA-INCONNU"),
        devis("D-PVC", "5.5", "CHA-ANCIEN"),       # volet solaire ΔR 0,22, pas > 0,22 : pas 5,5 %
        devis("D-BRUNO", "5.5", "CHA-ANCIEN"),     # produit de Bruno : Uw inconnu
    ])
    ecrire(tmp_path, "lignes_devis", [
        ligne(1, "D-OK", "KL-BAIE-ALU-02", accord="ACC-KLINE"),
        ligne(2, "D-PVC", "VR-SOLAIRE-BUB-08", accord="ACC-BUBENDORFF"),
        ligne(3, "D-BRUNO", "FEN-PVC-2V"),
        ligne(4, "D-SANS-AGE", "KL-BAIE-ALU-02"),  # accord K-Line oublié
    ])
    ecrire(tmp_path, "produits_alias", [
        {"alias": "Porte d'entrée alu", "produit_ref": "PE-ALU"}])
    ecrire(tmp_path, "poses", [
        {"id": 1, "semaine": 2, "jour": "mercredi", "client_id": "CLI-011", "client_source": "",
         "ouvrage": "Porte d'entrée alu", "heures_prevues": "8", "heures_reelles": "12",
         "note": "client absent"},
        {"id": 2, "semaine": 3, "jour": "lundi", "client_id": "CLI-007", "client_source": "",
         "ouvrage": "Fenêtre PVC 2 vantaux", "heures_prevues": "6", "heures_reelles": "8",
         "note": ""},
        {"id": 3, "semaine": 3, "jour": "mardi", "client_id": "CLI-007", "client_source": "",
         "ouvrage": "Fenêtre PVC 2 vantaux", "heures_prevues": "8", "heures_reelles": "9",
         "note": ""},                                 # +12,5 % : pas d'alerte
        {"id": 4, "semaine": 3, "jour": "jeudi", "client_id": "CLI-007", "client_source": "",
         "ouvrage": "Volet battant bois", "heures_prevues": "8", "heures_reelles": "",
         "note": ""},                                 # pas encore faite
    ])
    return tmp_path


def par_devis(alertes):
    return {a["cible"]["id"]: a for a in alertes}


def test_tva_reduite_sans_preuve(G, donnees):
    a = par_devis(c.tva_reduite_sans_preuve(G, donnees))
    assert set(a) == {"D-NEUF", "D-SANS-AGE", "D-PVC", "D-BRUNO"}
    assert a["D-NEUF"]["niveau"] == "urgent"
    assert a["D-SANS-AGE"]["niveau"] == "attention"
    assert "attestation" in a["D-SANS-AGE"]["message"]
    assert a["D-PVC"]["niveau"] == "urgent"
    assert "VR-SOLAIRE-BUB-08" in a["D-PVC"]["message"]
    assert a["D-BRUNO"]["niveau"] == "attention"
    assert "FEN-PVC-2V" in a["D-BRUNO"]["message"]
    assert "RGE-BAIE-02" in a["D-NEUF"]["sources"]


def test_accord_oublie(G, donnees):
    alertes = c.accord_oublie(G, donnees)
    assert [(x["cible"]["id"], x["sources"]) for x in alertes] == [("D-SANS-AGE", ["ACC-KLINE"])]
    assert alertes[0]["date_echeance"] == "2026-12-31"


def test_pose_depassee(G, donnees):
    alertes = {a["id"]: a for a in c.pose_depassee(G, donnees)}
    assert set(alertes) == {"ALR-POSE-1", "ALR-POSE-2"}
    assert alertes["ALR-POSE-1"]["niveau"] == "urgent"           # +50 %
    assert alertes["ALR-POSE-1"]["sources"] == ["PE-ALU"]         # via produits_alias
    assert alertes["ALR-POSE-2"]["niveau"] == "attention"        # +33 %
    assert alertes["ALR-POSE-2"]["sources"] == ["FEN-PVC-2V"]     # via le nom du graphe


def test_fichiers_absents(G, tmp_path):
    assert c.toutes(G, tmp_path) == []


def test_vraies_donnees_de_p1(G):
    alertes = c.toutes(G)
    assert alertes, "les CSV de data/clean/ doivent produire des alertes"
    for a in alertes:
        assert set(a) >= {"id", "type", "niveau", "message", "cible", "date_echeance"}
        assert a["niveau"] in {"info", "attention", "urgent"}
    assert len({a["id"] for a in alertes}) == len(alertes)
