"""Chaque route répond au format du contrat (section 4)."""

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_sante():
    r = client.get("/api/sante")
    assert r.status_code == 200
    assert r.json()["statut"] == "ok"


def test_tableau_de_bord_montants_en_chaines():
    r = client.get("/api/tableau-de-bord", params={"annee": 2026})
    assert r.status_code == 200
    corps = r.json()
    assert corps["periode"] == "2026"
    assert corps["taux_signature"] == "0.81"
    assert corps["ca_prevu_ht"] == "236400.00"
    assert set(corps["par_statut"]) == {"brouillon", "a_valider", "envoye", "signe", "refuse", "inconnu"}


def test_lister_devis_filtre_statut():
    r = client.get("/api/devis", params={"statut": "envoye"})
    assert r.status_code == 200
    assert {d["statut"] for d in r.json()} == {"envoye"}


def test_lister_devis_statut_inconnu_refuse():
    r = client.get("/api/devis", params={"statut": "n_importe_quoi"})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


def test_detail_devis_introuvable():
    r = client.get("/api/devis/D2026-999")
    assert r.status_code == 404
    assert r.json() == {"erreur": {"code": "DEVIS_INTROUVABLE",
                                   "message": "Le devis D2026-999 n'existe pas."}}


def test_pre_devis():
    r = client.post("/api/pre-devis", json={"notes": "visite Gaudin 14/10. baie 240 alu..."})
    assert r.status_code == 201
    corps = r.json()
    assert corps["statut"] == "a_valider"
    assert corps["totaux"] == {"total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99"}
    assert corps["lignes"][1]["produit_ref"] is None


def test_pre_devis_sans_notes():
    r = client.post("/api/pre-devis", json={})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


def test_validation_valide_puis_rejete():
    for decision, statut in [("valide", "envoye"), ("rejete", "refuse")]:
        r = client.post("/api/devis/D2026-096/validation",
                        json={"decision": decision, "valide_par": "Bruno"})
        assert r.status_code == 200
        assert r.json()["statut"] == statut


def test_validation_decision_invalide():
    r = client.post("/api/devis/D2026-096/validation",
                    json={"decision": "peut-etre", "valide_par": "Bruno"})
    assert r.status_code == 422


def test_question_toujours_sourcee():
    r = client.post("/api/questions", json={"question": "Quelle TVA pour des fenêtres dans une maison de 1978 ?"})
    assert r.status_code == 200
    corps = r.json()
    assert corps["trouve"] is True and corps["sources"]


def test_alertes():
    r = client.get("/api/alertes")
    assert r.status_code == 200
    assert {a["type"] for a in r.json()} == {"accord_expire", "hors_accord", "devis_sans_reponse"}


def test_brief():
    r = client.get("/api/brief")
    assert r.status_code == 200
    assert r.json()["date"] == "2026-12-18"


def test_route_inconnue_au_format_erreur():
    r = client.get("/api/nexiste-pas")
    assert r.status_code == 404
    assert r.json()["erreur"]["code"] == "ROUTE_INTROUVABLE"


def test_cors_front_local():
    r = client.options("/api/sante", headers={"Origin": "http://localhost:5173",
                                              "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
