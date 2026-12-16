"""POST /api/pre-devis enregistre le pré-devis en base (ticket #52).

L'IA est remplacée par l'exemple du contrat ou par une fausse fonction :
aucune clé, aucun appel payant.
"""

import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient

from api import appels_ia, fictif
from api.main import app
from ia.llm import LLMDelaiDepasse

client = TestClient(app)
NOTES = {"notes": "visite Gaudin 14/10. salon : baie 240 alu, dépose ok. maison 1978."}


def sans_ia(monkeypatch):
    monkeypatch.setattr(appels_ia, "module_ia", lambda nom: None)


def avec_agent(monkeypatch, fabriquer):
    agent = SimpleNamespace(pre_devis=fabriquer)
    monkeypatch.setattr(appels_ia, "module_ia", lambda nom: agent if nom == "ia.agent" else None)


def exemple(**changements):
    devis = fictif.copie(fictif.PRE_DEVIS)
    for ligne in devis["lignes"]:
        del ligne["id"]  # l'agent ne numérote pas les lignes
    devis.update(changements)
    return devis


def compter(base, table, condition="1=1", params=()):
    return sqlite3.connect(base).execute(f"SELECT COUNT(*) FROM {table} WHERE {condition}", params).fetchone()[0]


# --- Enregistrement --------------------------------------------------------------------------

def test_pre_devis_enregistre_en_a_valider(monkeypatch, base_par_test):
    sans_ia(monkeypatch)
    avant = compter(base_par_test, "devis")
    r = client.post("/api/pre-devis", json=NOTES)
    assert r.status_code == 201
    devis = r.json()
    assert devis["id"] == "D2026-096"  # le suivi s'arrête à D2026-095
    assert devis["statut"] == "a_valider"
    assert compter(base_par_test, "devis") == avant + 1
    assert compter(base_par_test, "devis", "id = ? AND genere_par_ia = 1", (devis["id"],)) == 1


def test_pre_devis_retrouve_ensuite(monkeypatch):
    sans_ia(monkeypatch)
    cree = client.post("/api/pre-devis", json=NOTES).json()
    lu = client.get(f"/api/devis/{cree['id']}").json()
    assert lu == cree
    assert lu["mentions_obligatoires"] == fictif.PRE_DEVIS["mentions_obligatoires"]
    assert lu["regles_appliquees"] == fictif.PRE_DEVIS["regles_appliquees"]
    assert lu["totaux"] == {"total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99"}


def test_lignes_enregistrees_avec_un_id(monkeypatch):
    sans_ia(monkeypatch)
    lignes = client.post("/api/pre-devis", json=NOTES).json()["lignes"]
    ids = [l["id"] for l in lignes]
    assert all(isinstance(i, int) for i in ids) and len(set(ids)) == len(ids) == 2
    assert [l["type_ligne"] for l in lignes] == ["produit", "pose"]


def test_numeros_qui_se_suivent(monkeypatch):
    sans_ia(monkeypatch)
    premier = client.post("/api/pre-devis", json=NOTES).json()["id"]
    second = client.post("/api/pre-devis", json=NOTES).json()["id"]
    assert (premier, second) == ("D2026-096", "D2026-097")


def test_numero_attribue_par_l_api_et_non_par_l_agent(monkeypatch):
    """L'agent lit des CSV figés : il renverrait toujours le même numéro."""
    avec_agent(monkeypatch, lambda notes, **kw: exemple(id="D2026-001"))
    assert client.post("/api/pre-devis", json=NOTES).json()["id"] == "D2026-096"


def test_tableau_de_bord_compte_le_nouveau_devis(monkeypatch):
    sans_ia(monkeypatch)
    avant = client.get("/api/tableau-de-bord").json()
    cree = client.post("/api/pre-devis", json=NOTES).json()
    apres = client.get("/api/tableau-de-bord").json()
    assert apres["nb_devis"] == avant["nb_devis"] + 1
    assert apres["par_statut"]["a_valider"] == avant["par_statut"]["a_valider"] + 1
    assert apres["derniers_devis"][0]["id"] == cree["id"]


def test_exemple_signale_qu_il_n_est_pas_tire_des_notes(monkeypatch):
    sans_ia(monkeypatch)
    points = client.post("/api/pre-devis", json=NOTES).json()["points_a_verifier"]
    assert points[0] == appels_ia.POINT_EXEMPLE


# --- Client et chantier ----------------------------------------------------------------------

def test_client_retrouve_par_son_nom(monkeypatch, base_par_test):
    """L'exemple du contrat dit CLI-007, mais CLI-007 est la Mairie de Saint-Sylvain :
    l'API rattache le devis au vrai client Gaudin."""
    sans_ia(monkeypatch)
    devis = client.post("/api/pre-devis", json=NOTES).json()
    gaudin = sqlite3.connect(base_par_test).execute(
        "SELECT id FROM clients WHERE nom = 'M. et Mme Gaudin'").fetchone()[0]
    assert devis["client"] == {"id": gaudin, "nom": "M. et Mme Gaudin"}
    assert gaudin != "CLI-007"


def test_nouveau_client_cree(monkeypatch, base_par_test):
    avec_agent(monkeypatch, lambda notes, **kw: exemple(client={"id": "", "nom": "Mme Nouvelle"}))
    devis = client.post("/api/pre-devis", json=NOTES).json()
    assert devis["client"]["nom"] == "Mme Nouvelle"
    assert compter(base_par_test, "clients", "nom = 'Mme Nouvelle'") == 1


def test_chantier_d_un_autre_client_non_reutilise(monkeypatch, base_par_test):
    """CHA-031 appartient à un autre client : on crée un nouveau chantier pour les Gaudin."""
    sans_ia(monkeypatch)
    devis = client.post("/api/pre-devis", json=NOTES).json()
    assert devis["chantier"]["id"] != "CHA-031"
    assert devis["chantier"]["annee_construction"] == 1978
    notes = sqlite3.connect(base_par_test).execute(
        "SELECT notes_brutes FROM chantiers WHERE id = ?", (devis["chantier"]["id"],)).fetchone()[0]
    assert notes == NOTES["notes"]


def test_chantier_du_meme_client_reutilise(monkeypatch, base_par_test):
    con = sqlite3.connect(base_par_test)
    chantier_id, client_id = con.execute("SELECT id, client_id FROM chantiers LIMIT 1").fetchone()
    nom = con.execute("SELECT nom FROM clients WHERE id = ?", (client_id,)).fetchone()[0]
    avec_agent(monkeypatch, lambda notes, **kw: exemple(
        client={"id": client_id, "nom": nom}, chantier={"id": chantier_id}))
    assert client.post("/api/pre-devis", json=NOTES).json()["chantier"]["id"] == chantier_id


# --- Rien n'est enregistré si l'IA échoue -------------------------------------------------------

def test_rien_enregistre_si_l_ia_echoue(monkeypatch, base_par_test):
    def en_panne(*args, **kwargs):
        raise LLMDelaiDepasse("trop long")
    avec_agent(monkeypatch, en_panne)
    avant = compter(base_par_test, "devis")
    assert client.post("/api/pre-devis", json=NOTES).status_code == 504
    assert compter(base_par_test, "devis") == avant


def test_duree_de_preparation_enregistree(monkeypatch, base_par_test):
    avec_agent(monkeypatch, lambda notes, **kw: exemple(duree_ms=18400))
    devis = client.post("/api/pre-devis", json=NOTES).json()
    assert devis["duree_ms"] == 18400
    minutes = sqlite3.connect(base_par_test).execute(
        "SELECT duree_preparation_min FROM devis WHERE id = ?", (devis["id"],)).fetchone()[0]
    assert minutes == 1  # arrondi à la minute supérieure dans la colonne de P1
