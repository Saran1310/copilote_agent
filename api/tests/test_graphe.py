"""Le graphe de P2 est bien accessible depuis l'API."""

from fastapi.testclient import TestClient

from api import graphe
from api.main import app

client = TestClient(app)


def test_sante_indique_le_graphe():
    assert client.get("/api/sante").json()["graphe"] == "ok"


def test_graphe_construit_une_seule_fois():
    assert graphe.graphe() is graphe.graphe()
    assert graphe.graphe().number_of_nodes() == 56


def test_requetes_depuis_l_api():
    G = graphe.graphe()
    tva = graphe.requetes.quelle_tva(G, "KL-BAIE-ALU-02", annee_construction=1978)
    assert tva["taux"] == 5.5
    assert tva["regle"] == "RGE-BAIE-02"
    assert {a["accord_id"] for a in graphe.requetes.alertes(G)} >= {"ACC-KLINE"}


def test_erreur_du_graphe_ecrite_dans_les_logs(monkeypatch, caplog):
    def casse():
        raise FileNotFoundError("data/clean/graphe/produits.csv")
    monkeypatch.setattr(graphe, "graphe", casse)
    assert graphe.etat() == "erreur"
    assert "produits.csv" in caplog.text

