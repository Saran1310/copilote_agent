"""GET /api/brief : le point du matin, écrit à partir des vraies données (ticket #54).

Le texte est produit par le code, sans LLM : aucune clé, aucun appel payant.
"""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from api import appels_ia, donnees
from api.main import app

client = TestClient(app)
NOTES = {"notes": "visite Gaudin 14/10. salon : baie 240 alu, dépose ok. maison 1978."}


@pytest.fixture
def le_16_decembre(monkeypatch):
    monkeypatch.setattr(donnees, "aujourd_hui", lambda: date(2026, 12, 16))


def test_brief_au_format_du_contrat(le_16_decembre):
    r = client.get("/api/brief")
    assert r.status_code == 200
    brief = r.json()
    assert set(brief) == {"date", "texte", "alertes", "devis_a_valider"}
    assert brief["date"] == "2026-12-16"
    assert brief["texte"].startswith("Bonjour Bruno, nous sommes le mercredi 16 décembre 2026.")


def test_brief_resume_les_vraies_alertes(le_16_decembre):
    texte = client.get("/api/brief").json()["texte"]
    assert "Aucun devis n'attend votre validation." in texte
    assert ("4 accords fournisseurs expirent le 31/12/2026, dans 15 jours "
            "(K-Line, Deceuninck, Bubendorff, Somfy / Bubendorff)") in texte
    assert "BOIS-FEN-MELEZE-13 (Millet Portes & Fenêtres)" in texte
    # Les 30 devis envoyés de la base ont plus de 15 jours ; les plus récents sont cités d'abord.
    assert "30 devis envoyés attendent une réponse depuis plus de 15 jours" in texte
    assert "D2026-092 (envoyé le 19/11/2026)" in texte


def test_brief_ne_garde_que_les_alertes_a_traiter(le_16_decembre):
    brief = client.get("/api/brief").json()
    assert brief["alertes"]
    assert {a["niveau"] for a in brief["alertes"]} <= {"urgent", "attention"}
    toutes = client.get("/api/alertes").json()
    assert len(brief["alertes"]) == sum(a["niveau"] != "info" for a in toutes)
    # Les champs internes (fournisseur, produit_ref) ne sortent pas de l'API.
    assert all(set(a) <= {"id", "type", "niveau", "message", "cible", "date_echeance", "date_envoi"}
               for a in brief["alertes"] + toutes)


def test_brief_cite_le_pre_devis_a_valider_puis_l_oublie(monkeypatch, le_16_decembre):
    monkeypatch.setattr(appels_ia, "module_ia", lambda nom: None)
    cree = client.post("/api/pre-devis", json=NOTES).json()
    brief = client.get("/api/brief").json()
    assert [d["id"] for d in brief["devis_a_valider"]] == [cree["id"]]
    assert "1 devis préparé par le copilote attend votre validation" in brief["texte"]
    assert f"{cree['id']} (M. et Mme Gaudin, 572,50 € HT)" in brief["texte"]

    client.post(f"/api/devis/{cree['id']}/validation", json={"decision": "valide", "valide_par": "Bruno"})
    assert client.get("/api/brief").json()["devis_a_valider"] == []


def test_brief_accords_urgents_le_dernier_jour(monkeypatch):
    monkeypatch.setattr(donnees, "aujourd_hui", lambda: date(2026, 12, 31))
    brief = client.get("/api/brief").json()
    assert "expirent le 31/12/2026, aujourd'hui" in brief["texte"]
    assert any(a["niveau"] == "urgent" for a in brief["alertes"])


def test_mise_en_forme():
    assert donnees.date_en_lettres(date(2027, 1, 1)) == "vendredi 1er janvier 2027"
    assert donnees.euros(Decimal("4785.88")) == "4 785,88 €"
    assert donnees.euros(Decimal("572.5")) == "572,50 €"
    assert donnees.euros(None) == "montant inconnu"
