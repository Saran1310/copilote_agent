"""Chaque route répond au format du contrat (section 4).

Les chiffres des routes branchées sur les vraies données sont recalculés ici,
directement depuis data/clean/devis.csv, sans passer par le SQL de l'API.
"""

import csv
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import appels_ia, donnees
from api.main import app

client = TestClient(app)
DEVIS_CSV = Path(__file__).resolve().parents[2] / "data" / "clean" / "devis.csv"
JOUR_DEMO = date(2026, 12, 16)


@pytest.fixture
def devis_csv():
    with open(DEVIS_CSV, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def jour_fixe(monkeypatch):
    """Fige la date du jour pour que les alertes soient rejouables."""
    monkeypatch.setattr(donnees, "aujourd_hui", lambda: JOUR_DEMO)
    return JOUR_DEMO


# --- Santé --------------------------------------------------------------------

def test_sante():
    r = client.get("/api/sante")
    assert r.status_code == 200
    assert r.json()["statut"] == "ok"
    assert r.json()["base"] == "ok"


def test_sante_sans_base(monkeypatch, tmp_path):
    monkeypatch.setattr(donnees.config, "DB_PATH", str(tmp_path / "absente.db"))
    assert client.get("/api/sante").json()["base"] == "indisponible"


def test_base_absente_erreur_503(monkeypatch, tmp_path):
    monkeypatch.setattr(donnees.config, "DB_PATH", str(tmp_path / "absente.db"))
    r = client.get("/api/devis")
    assert r.status_code == 503
    assert r.json()["erreur"]["code"] == "BASE_INDISPONIBLE"


# --- Tableau de bord (vraies données) -----------------------------------------------

def test_tableau_de_bord_chiffres_du_suivi(devis_csv):
    r = client.get("/api/tableau-de-bord", params={"annee": 2026})
    assert r.status_code == 200
    corps = r.json()

    devis_2026 = [d for d in devis_csv if d["date_creation"].startswith("2026")]
    signes = [d for d in devis_2026 if d["statut"] == "signe"]
    refuses = [d for d in devis_2026 if d["statut"] == "refuse"]
    envoyes = [d for d in devis_2026 if d["statut"] == "envoye"]

    assert corps["periode"] == "2026"
    assert corps["nb_devis"] == len(devis_2026)
    assert corps["par_statut"]["signe"] == len(signes)
    attendu = (Decimal(len(signes)) / Decimal(len(signes) + len(refuses))).quantize(Decimal("0.01"))
    assert corps["taux_signature"] == str(attendu)
    assert Decimal(corps["ca_signe_ht"]) == sum(Decimal(d["total_ht"]) for d in signes)
    assert Decimal(corps["ca_prevu_ht"]) == sum(Decimal(d["total_ht"]) for d in envoyes)


def test_tableau_de_bord_coherent_avec_la_vue_de_p1(base_de_test):
    """Notre calcul donne les mêmes chiffres que la vue v_tableau_de_bord de P1."""
    import sqlite3
    vue = sqlite3.connect(base_de_test).execute(
        "SELECT nb_devis, taux_signature, ca_signe_ht, ca_prevu_ht FROM v_tableau_de_bord").fetchone()
    corps = client.get("/api/tableau-de-bord", params={"annee": 2026}).json()
    assert corps["nb_devis"] == vue[0]
    assert corps["taux_signature"] == str(Decimal(str(vue[1])).quantize(Decimal("0.01")))
    assert Decimal(corps["ca_signe_ht"]) == Decimal(str(vue[2]))
    assert Decimal(corps["ca_prevu_ht"]) == Decimal(str(vue[3]))


def test_tableau_de_bord_montants_en_chaines():
    corps = client.get("/api/tableau-de-bord", params={"annee": 2026}).json()
    for champ in ["ca_signe_ht", "ca_prevu_ht", "taux_signature"]:
        assert re.fullmatch(r"\d+\.\d{2}", corps[champ]), champ
    assert set(corps["par_statut"]) == {"brouillon", "a_valider", "envoye", "signe", "refuse", "inconnu"}
    assert len(corps["derniers_devis"]) == donnees.NB_DERNIERS_DEVIS


def test_tableau_de_bord_annee_sans_devis():
    corps = client.get("/api/tableau-de-bord", params={"annee": 2020}).json()
    assert corps["nb_devis"] == 0
    assert corps["taux_signature"] is None
    assert corps["ca_prevu_ht"] == "0.00"


# --- Devis (vraies données) --------------------------------------------------------

def test_lister_devis_tous(devis_csv):
    r = client.get("/api/devis")
    assert r.status_code == 200
    assert len(r.json()) == len(devis_csv)


def test_lister_devis_filtre_statut(devis_csv):
    r = client.get("/api/devis", params={"statut": "envoye"})
    assert r.status_code == 200
    assert {d["statut"] for d in r.json()} == {"envoye"}
    assert len(r.json()) == sum(1 for d in devis_csv if d["statut"] == "envoye")


def test_lister_devis_statut_inconnu_refuse():
    r = client.get("/api/devis", params={"statut": "n_importe_quoi"})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


def test_detail_devis_pasquier():
    r = client.get("/api/devis/D2026-001")
    assert r.status_code == 200
    corps = r.json()
    assert corps["client"]["nom"] == "Mme Pasquier"
    assert corps["statut"] == "signe"
    assert corps["totaux"] == {"total_ht": "7920.00", "total_tva": "435.60", "total_ttc": "8355.60"}
    # Le suivi ne donne que le total : pas de lignes, et on le dit.
    assert corps["lignes"] == []
    assert any("seul le total" in p for p in corps["points_a_verifier"])


def test_detail_devis_introuvable():
    r = client.get("/api/devis/D2026-999")
    assert r.status_code == 404
    assert r.json() == {"erreur": {"code": "DEVIS_INTROUVABLE",
                                   "message": "Le devis D2026-999 n'existe pas."}}


# --- Alertes (vraies données) --------------------------------------------------------

def test_alertes_accords_au_16_decembre(jour_fixe):
    r = client.get("/api/alertes")
    assert r.status_code == 200
    alertes = {a["id"]: a for a in r.json()}

    # Les 4 accords actifs finissent le 31/12/2026 : dans 15 jours -> attention.
    for acc in ["ACC-KLINE", "ACC-DECEUNINCK", "ACC-BUBENDORFF", "ACC-SOMFYBUBENDORFF"]:
        a = alertes[f"ALR-{acc}"]
        assert a["type"] == "accord_expire" and a["niveau"] == "attention"
        assert a["date_echeance"] == "2026-12-31"

    # Millet : accord expiré -> le mélèze est hors accord.
    ha = alertes["ALR-HA-BOIS-FEN-MELEZE-13"]
    assert ha["type"] == "hors_accord"
    assert ha["cible"] == {"type": "accord", "id": "ACC-MILLETPORTESFENETRES"}


def test_alerte_accord_urgent_sous_7_jours(monkeypatch):
    monkeypatch.setattr(donnees, "aujourd_hui", lambda: date(2026, 12, 27))
    a = {x["id"]: x for x in client.get("/api/alertes").json()}["ALR-ACC-KLINE"]
    assert a["niveau"] == "urgent"


def test_pas_d_alerte_accord_a_plus_de_30_jours(monkeypatch):
    monkeypatch.setattr(donnees, "aujourd_hui", lambda: date(2026, 11, 1))
    ids = {x["id"] for x in client.get("/api/alertes").json()}
    assert "ALR-ACC-KLINE" not in ids


def test_alertes_devis_sans_reponse(jour_fixe, devis_csv):
    alertes = [a for a in client.get("/api/alertes").json() if a["type"] == "devis_sans_reponse"]
    attendus = {
        d["id"] for d in devis_csv
        if d["statut"] == "envoye" and not d["date_reponse"]
        and (jour_fixe - date.fromisoformat(d["date_envoi"])).days >= donnees.JOURS_SANS_REPONSE
    }
    assert {a["cible"]["id"] for a in alertes} == attendus
    d018 = next(a for a in alertes if a["cible"]["id"] == "D2026-018")
    assert d018["message"] == "Devis D2026-018 envoyé il y a 57 jours sans réponse."


def test_alertes_triees_par_niveau(jour_fixe):
    niveaux = [a["niveau"] for a in client.get("/api/alertes").json()]
    ordre = [donnees.ORDRE_NIVEAUX[n] for n in niveaux]
    assert ordre == sorted(ordre)


# --- Routes de l'IA, sans l'IA de P3 (exemple du contrat) ------------------------------------
# Le branchement sur la vraie IA et ses erreurs sont testés dans test_appels_ia.py.

@pytest.fixture
def sans_ia(monkeypatch):
    """Comme si ia/agent.py et ia/rag.py n'existaient pas : l'API renvoie l'exemple du contrat."""
    monkeypatch.setattr(appels_ia, "module_ia", lambda nom: None)


def test_pre_devis(sans_ia):
    r = client.post("/api/pre-devis", json={"notes": "visite Gaudin 14/10. baie 240 alu..."})
    assert r.status_code == 201
    corps = r.json()
    assert corps["statut"] == "a_valider"
    assert corps["totaux"] == {"total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99"}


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


def test_question_toujours_sourcee(sans_ia):
    r = client.post("/api/questions", json={"question": "Quelle TVA pour des fenêtres dans une maison de 1978 ?"})
    assert r.status_code == 200
    assert r.json()["trouve"] is True and r.json()["sources"]


def test_brief():
    r = client.get("/api/brief")
    assert r.status_code == 200


# --- Généralités -------------------------------------------------------------------------

def test_route_inconnue_au_format_erreur():
    r = client.get("/api/nexiste-pas")
    assert r.status_code == 404
    assert r.json()["erreur"]["code"] == "ROUTE_INTROUVABLE"


def test_cors_front_local():
    r = client.options("/api/sante", headers={"Origin": "http://localhost:5173",
                                              "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


# --- Écarts du front (docs/front-ecarts-contrat.md, n° 6, 8, 13, 14) -----------------------

def test_lignes_du_pre_devis_ont_un_id(sans_ia):
    lignes = client.post("/api/pre-devis", json={"notes": "visite Gaudin"}).json()["lignes"]
    assert [l["id"] for l in lignes] == [1, 2]


def test_validation_correction_par_id():
    r = client.post("/api/devis/D2026-096/validation",
                    json={"decision": "valide", "lignes": [{"id": 1, "quantite": "2"}], "valide_par": "Bruno"})
    assert r.status_code == 200


def test_validation_correction_par_produit_ref_toujours_acceptee():
    """Le front actuel envoie produit_ref : il ne doit pas casser."""
    r = client.post("/api/devis/D2026-096/validation",
                    json={"decision": "valide", "valide_par": "Bruno",
                          "lignes": [{"produit_ref": "PVC-FEN-CONF-04", "quantite": "2"}]})
    assert r.status_code == 200


def test_validation_correction_sans_id_ni_produit_ref_refusee():
    r = client.post("/api/devis/D2026-096/validation",
                    json={"decision": "valide", "lignes": [{"quantite": "2"}], "valide_par": "Bruno"})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


def test_validation_duree_de_relecture():
    ok = client.post("/api/devis/D2026-096/validation",
                     json={"decision": "valide", "valide_par": "Bruno", "duree_validation_ms": 100000})
    assert ok.status_code == 200
    negative = client.post("/api/devis/D2026-096/validation",
                           json={"decision": "valide", "valide_par": "Bruno", "duree_validation_ms": -5})
    assert negative.status_code == 422


def test_alerte_devis_sans_reponse_donne_la_date_d_envoi(jour_fixe, devis_csv):
    alertes = client.get("/api/alertes").json()
    d018 = next(a for a in alertes if a["cible"]["id"] == "D2026-018")
    attendu = next(d["date_envoi"] for d in devis_csv if d["id"] == "D2026-018")
    assert d018["date_envoi"] == attendu == "2026-10-20"
    kline = next(a for a in alertes if a["id"] == "ALR-ACC-KLINE")
    assert kline["date_envoi"] is None
