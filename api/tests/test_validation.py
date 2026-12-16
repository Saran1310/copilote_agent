"""POST /api/devis/{id}/validation : Bruno valide, corrige ou rejette (ticket #52).

Chaque test crée d'abord un pré-devis à partir de l'exemple du contrat
(aucune IA appelée) : 1 fenêtre à 435,00 € + 2,5 h de pose à 55,00 €,
TVA 5,5 %, soit 572,50 € HT, 31,49 € de TVA, 603,99 € TTC.
"""

import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient

from api import appels_ia, donnees, fictif
from api.main import app

client = TestClient(app)
NOTES = {"notes": "visite Gaudin 14/10. salon : baie 240 alu, dépose ok. maison 1978."}


def creer_pre_devis(monkeypatch, devis=None):
    if devis is None:
        monkeypatch.setattr(appels_ia, "module_ia", lambda nom: None)
    else:
        agent = SimpleNamespace(pre_devis=lambda *args, **kwargs: devis)
        monkeypatch.setattr(appels_ia, "module_ia", lambda nom: agent if nom == "ia.agent" else None)
    r = client.post("/api/pre-devis", json=NOTES)
    assert r.status_code == 201
    return r.json()


def valider(devis_id, decision="valide", lignes=(), **autres):
    return client.post(f"/api/devis/{devis_id}/validation",
                       json={"decision": decision, "lignes": list(lignes), "valide_par": "Bruno", **autres})


def ligne(devis, type_ligne):
    return next(l for l in devis["lignes"] if l["type_ligne"] == type_ligne)


def en_base(base, requete, params):
    con = sqlite3.connect(base)
    con.row_factory = sqlite3.Row
    return con.execute(requete, params).fetchone()


# --- Décision -----------------------------------------------------------------------------

def test_valide_sans_correction(monkeypatch, base_par_test):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"])
    assert r.status_code == 200
    valide = r.json()
    assert valide["statut"] == "envoye"
    assert valide["lignes"] == devis["lignes"]
    assert valide["totaux"] == devis["totaux"]
    d = en_base(base_par_test, "SELECT * FROM devis WHERE id = ?", (devis["id"],))
    assert d["valide_par"] == "Bruno"
    assert d["date_envoi"] == donnees.aujourd_hui().isoformat()


def test_rejete(monkeypatch, base_par_test):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], "rejete", [{"id": ligne(devis, "produit")["id"], "quantite": "5"}])
    assert r.status_code == 200
    assert r.json()["statut"] == "refuse"
    assert r.json()["lignes"] == devis["lignes"]  # les corrections d'un devis rejeté sont ignorées
    d = en_base(base_par_test, "SELECT * FROM devis WHERE id = ?", (devis["id"],))
    assert d["valide_par"] == "Bruno" and d["date_envoi"] is None


def test_duree_de_relecture_enregistree(monkeypatch, base_par_test):
    devis = creer_pre_devis(monkeypatch)
    valider(devis["id"], duree_validation_ms=100000)
    ia = en_base(base_par_test, "SELECT * FROM devis_ia WHERE devis_id = ?", (devis["id"],))
    assert ia["duree_validation_ms"] == 100000
    assert ia["date_validation"].startswith(donnees.aujourd_hui().isoformat())


def test_duree_de_relecture_negative_refusee(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], duree_validation_ms=-5)
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


# --- Corrections et recalcul ----------------------------------------------------------------

def test_quantite_corrigee_par_id_et_pose_ajustee(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], lignes=[{"id": ligne(devis, "produit")["id"], "quantite": "2"}])
    assert r.status_code == 200
    valide = r.json()
    produit, pose = ligne(valide, "produit"), ligne(valide, "pose")
    assert (produit["quantite"], produit["total_ht"]) == ("2", "870.00")
    assert (pose["quantite"], pose["total_ht"]) == ("5", "275.00")  # 2 fenêtres : deux fois plus de pose
    # 1145,00 × 5,5 % = 62,975 -> 62,98
    assert valide["totaux"] == {"total_ht": "1145.00", "total_tva": "62.98", "total_ttc": "1207.98"}


def test_devis_relu_identique_apres_validation(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    valide = valider(devis["id"], lignes=[{"id": ligne(devis, "produit")["id"], "quantite": "2"}]).json()
    assert client.get(f"/api/devis/{devis['id']}").json() == valide


def test_correction_par_produit_ref_toujours_acceptee(monkeypatch):
    """Le front actuel envoie produit_ref : il ne doit pas casser."""
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], lignes=[{"produit_ref": "PVC-FEN-CONF-04", "quantite": "2"}])
    assert r.status_code == 200
    assert r.json()["totaux"]["total_ht"] == "1145.00"


def test_pose_corrigee_a_la_main_l_emporte(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], lignes=[{"id": ligne(devis, "produit")["id"], "quantite": "2"},
                                     {"id": ligne(devis, "pose")["id"], "quantite": "4"}])
    valide = r.json()
    assert ligne(valide, "pose")["quantite"] == "4"
    assert ligne(valide, "pose")["total_ht"] == "220.00"
    assert valide["totaux"] == {"total_ht": "1090.00", "total_tva": "59.95", "total_ttc": "1149.95"}


def test_pose_seule_corrigee(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    valide = valider(devis["id"], lignes=[{"id": ligne(devis, "pose")["id"], "quantite": "3"}]).json()
    assert ligne(valide, "produit")["total_ht"] == "435.00"
    assert ligne(valide, "pose")["total_ht"] == "165.00"
    assert valide["totaux"] == {"total_ht": "600.00", "total_tva": "33.00", "total_ttc": "633.00"}


def test_tva_arrondie_par_taux_comme_l_agent(monkeypatch):
    """Deux taux dans le même devis : la TVA est arrondie une fois par taux."""
    devis = fictif.copie(fictif.PRE_DEVIS)
    for l in devis["lignes"]:
        del l["id"]
    devis["lignes"][1]["taux_tva"] = "20"
    devis["totaux"] = {"total_ht": "572.50", "total_tva": "51.43", "total_ttc": "623.93"}
    cree = creer_pre_devis(monkeypatch, devis)
    valide = valider(cree["id"], lignes=[{"id": ligne(cree, "produit")["id"], "quantite": "3"}]).json()
    # produit 1305,00 à 5,5 % -> 71,7750 -> 71,78 ; pose 7,5 h = 412,50 à 20 % -> 82,50
    assert valide["totaux"] == {"total_ht": "1717.50", "total_tva": "154.28", "total_ttc": "1871.78"}


# --- Refus -----------------------------------------------------------------------------------

def test_devis_inconnu():
    r = valider("D2026-999")
    assert r.status_code == 404
    assert r.json()["erreur"]["code"] == "DEVIS_INTROUVABLE"


def test_devis_deja_valide(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    assert valider(devis["id"]).status_code == 200
    r = valider(devis["id"], "rejete")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "DEVIS_DEJA_TRAITE"


def test_devis_du_suivi_non_validable():
    """D2026-001 est un devis signé du suivi de Bruno : on ne le revalide pas."""
    r = valider("D2026-001")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "DEVIS_DEJA_TRAITE"


def test_ligne_d_un_autre_devis_refusee_et_rien_change(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], lignes=[{"id": 999, "quantite": "2"}])
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"
    assert client.get(f"/api/devis/{devis['id']}").json() == devis  # toujours a_valider, rien écrit


def test_produit_ref_ambigu_refuse(monkeypatch):
    devis = fictif.copie(fictif.PRE_DEVIS)
    for l in devis["lignes"]:
        del l["id"]
    devis["lignes"] = devis["lignes"] * 2  # deux fois la même fenêtre
    cree = creer_pre_devis(monkeypatch, devis)
    r = valider(cree["id"], lignes=[{"produit_ref": "PVC-FEN-CONF-04", "quantite": "2"}])
    assert r.status_code == 422
    assert "id" in r.json()["erreur"]["message"]


def test_quantite_nulle_refusee(monkeypatch):
    devis = creer_pre_devis(monkeypatch)
    r = valider(devis["id"], lignes=[{"id": ligne(devis, "produit")["id"], "quantite": "0"}])
    assert r.status_code == 422


def baie_gaudin():
    """Baie KL-BAIE-ALU-02 avec dépose totale : 4,5 h × 1,25 = 5,625 h de pose à 55 €."""
    devis = fictif.copie(fictif.PRE_DEVIS)
    produit, pose = devis["lignes"]
    del produit["id"], pose["id"]
    produit.update(produit_ref="KL-BAIE-ALU-02", prix_unitaire_ht="1470.00", total_ht="1470.00", accord_id=None)
    pose.update(quantite="5.625", total_ht="309.38")
    devis["totaux"] = {"total_ht": "1779.38", "total_tva": "97.87", "total_ttc": "1877.25"}
    return devis


def test_heures_de_pose_a_trois_decimales_conservees(monkeypatch):
    """Cas Gaudin relevé par Saran : baie avec dépose totale, 4,5 h × 1,25 = 5,625 h.
    L'API garde les 3 décimales : 309,38 € à l'enregistrement comme à la validation (pas 309,65 €)."""
    devis = baie_gaudin()
    cree = creer_pre_devis(monkeypatch, devis)
    assert (ligne(cree, "pose")["quantite"], ligne(cree, "pose")["total_ht"]) == ("5.625", "309.38")

    valide = valider(cree["id"], lignes=[{"id": ligne(cree, "pose")["id"], "quantite": "5.625"}]).json()
    assert ligne(valide, "pose")["total_ht"] == "309.38"
    assert valide["totaux"] == devis["totaux"]


def test_heures_de_pose_a_trois_decimales_suivent_le_produit(monkeypatch):
    devis = baie_gaudin()
    cree = creer_pre_devis(monkeypatch, devis)
    valide = valider(cree["id"], lignes=[{"id": ligne(cree, "produit")["id"], "quantite": "2"}]).json()
    assert (ligne(valide, "pose")["quantite"], ligne(valide, "pose")["total_ht"]) == ("11.25", "618.75")
    # 2940,00 + 618,75 = 3558,75 ; TVA 5,5 % = 195,73125 -> 195,73
    assert valide["totaux"] == {"total_ht": "3558.75", "total_tva": "195.73", "total_ttc": "3754.48"}
