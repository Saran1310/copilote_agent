"""Branchement sur l'IA de P3 : délai et erreurs (tickets #52 et #53).

L'IA est remplacée par de fausses fonctions : aucun appel payant, aucune clé.
"""

import importlib
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import appels_ia, fictif
from api.main import app
from ia.llm import LLMDelaiDepasse, LLMErreur, LLMNonConfigure

client = TestClient(app)
NOTES = {"notes": "visite Gaudin 14/10. baie 240 alu, dépose ok. maison 1978."}
QUESTION = {"question": "Quelle TVA pour des fenêtres dans une maison de 1978 ?"}


def fausse_ia(monkeypatch, pre_devis=None, repondre=None):
    """Fait croire que P3 a livré ia/agent.py et ia/rag.py."""
    modules = {
        "ia.agent": SimpleNamespace(pre_devis=pre_devis) if pre_devis else None,
        "ia.rag": SimpleNamespace(repondre=repondre) if repondre else None,
        "ia.llm": importlib.import_module("ia.llm"),
    }
    monkeypatch.setattr(appels_ia, "module_ia", lambda nom: modules.get(nom))


def leve(erreur):
    def fonction(*args, **kwargs):
        raise erreur
    return fonction


# --- Délai dépassé : 504 LLM_DELAI_DEPASSE ------------------------------------------------

def test_pre_devis_delai_depasse_504(monkeypatch):
    """L'IA met plus longtemps que le délai maximum : l'API n'attend pas et répond 504."""
    monkeypatch.setattr(appels_ia, "DELAI_MAX_S", 0.2)

    def ia_lente(*args, **kwargs):
        time.sleep(2)

    fausse_ia(monkeypatch, pre_devis=ia_lente)
    debut = time.perf_counter()
    r = client.post("/api/pre-devis", json=NOTES)
    assert time.perf_counter() - debut < 1.5
    assert r.status_code == 504
    assert r.json()["erreur"]["code"] == "LLM_DELAI_DEPASSE"


def test_pre_devis_delai_signale_par_le_llm_504(monkeypatch):
    """Le module de P3 signale lui-même le délai (LLMDelaiDepasse)."""
    fausse_ia(monkeypatch, pre_devis=leve(LLMDelaiDepasse("Le LLM n'a pas répondu à temps.")))
    r = client.post("/api/pre-devis", json=NOTES)
    assert r.status_code == 504
    assert r.json()["erreur"]["code"] == "LLM_DELAI_DEPASSE"


def test_questions_delai_depasse_504(monkeypatch):
    fausse_ia(monkeypatch, repondre=leve(LLMDelaiDepasse("trop long")))
    r = client.post("/api/questions", json=QUESTION)
    assert r.status_code == 504
    assert r.json()["erreur"]["code"] == "LLM_DELAI_DEPASSE"


def test_delai_du_contrat_60_s():
    assert appels_ia.DELAI_MAX_S == 60


# --- Autres erreurs de l'IA --------------------------------------------------------------

def test_cle_absente_503(monkeypatch):
    fausse_ia(monkeypatch, pre_devis=leve(LLMNonConfigure("LLM_API_KEY est vide")))
    r = client.post("/api/pre-devis", json=NOTES)
    assert r.status_code == 503
    assert r.json() == {"erreur": {"code": "LLM_NON_CONFIGURE", "message": "LLM_API_KEY est vide"}}


def test_erreur_llm_502(monkeypatch):
    fausse_ia(monkeypatch, repondre=leve(LLMErreur("Limite d'appels au LLM atteinte")))
    r = client.post("/api/questions", json=QUESTION)
    assert r.status_code == 502
    assert r.json()["erreur"]["code"] == "LLM_ERREUR"


def test_note_refusee_par_l_agent_422(monkeypatch):
    fausse_ia(monkeypatch, pre_devis=leve(ValueError("La note de chantier est vide.")))
    r = client.post("/api/pre-devis", json={"notes": "   "})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "ENTREE_INVALIDE"


# --- Réponses normales de l'IA -------------------------------------------------------------

def test_pre_devis_appelle_l_agent(monkeypatch):
    recu = {}

    def agent(notes, client_id=None, chantier_id=None):
        recu.update(notes=notes, client_id=client_id)
        devis = fictif.copie(fictif.PRE_DEVIS)
        del devis["duree_ms"]
        return devis

    fausse_ia(monkeypatch, pre_devis=agent)
    r = client.post("/api/pre-devis", json={**NOTES, "client_id": "CLI-007"})
    assert r.status_code == 201
    assert recu == {"notes": NOTES["notes"], "client_id": "CLI-007"}
    assert isinstance(r.json()["duree_ms"], int)  # chronométré par l'API


def test_questions_appelle_le_rag(monkeypatch):
    reponse = {"reponse": "Information non trouvée dans le référentiel.", "sources": [], "trouve": False}
    fausse_ia(monkeypatch, repondre=lambda question: reponse)
    r = client.post("/api/questions", json=QUESTION)
    assert r.status_code == 200
    assert r.json() == reponse


def test_sans_ia_livree_exemple_du_contrat(monkeypatch):
    fausse_ia(monkeypatch)
    assert client.post("/api/pre-devis", json=NOTES).json()["id"] == "D2026-096"
    assert client.get("/api/sante").json()["llm"] == "fictif"


def test_sante_ia_branchee(monkeypatch):
    fausse_ia(monkeypatch, repondre=lambda q: {})
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "cle-de-test")
    sante = client.get("/api/sante").json()
    assert sante["llm"] == "branche"
    assert sante["mode"] == "complet"


def test_sante_ia_sans_cle(monkeypatch):
    """Oubli de la clé sur Render : la santé le dit, sans appeler le LLM."""
    fausse_ia(monkeypatch, repondre=lambda q: {})
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "")
    sante = client.get("/api/sante").json()
    assert sante["llm"] == "non_configure"
    assert sante["mode"] == "partiel"


def test_sante_fournisseur_inconnu(monkeypatch):
    fausse_ia(monkeypatch, repondre=lambda q: {})
    monkeypatch.setenv("LLM_PROVIDER", "inconnu")
    monkeypatch.setenv("LLM_API_KEY", "cle-de-test")
    assert client.get("/api/sante").json()["llm"] == "non_configure"
