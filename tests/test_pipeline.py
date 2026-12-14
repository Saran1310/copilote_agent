"""Test de bout en bout : pipeline complet sur les vrais fichiers de data/raw.

Les sorties vont dans un dossier temporaire : data/clean n'est pas touché.
"""

import re
import sqlite3

import pytest

from src.ingest import run_all
from src.ingest.common import FICHIERS, RAW_DIR, empreinte, trouver_fichier
from src.ingest.normalize import STATUTS


@pytest.fixture(scope="module")
def sortie(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("pipeline")
    empreintes = {cle: empreinte(trouver_fichier(cle)) for cle in FICHIERS}
    chemin_db = run_all.executer(RAW_DIR, dossier / "clean")
    return {"db": chemin_db, "empreintes": empreintes}


@pytest.fixture(scope="module")
def con(sortie):
    connexion = sqlite3.connect(sortie["db"])
    yield connexion
    connexion.close()


def _un(con, requete):
    return con.execute(requete).fetchone()[0]


def test_fichiers_bruts_inchanges(sortie):
    assert {cle: empreinte(trouver_fichier(cle)) for cle in FICHIERS} == sortie["empreintes"]


def test_tables_du_contrat_et_cles_etrangeres(con):
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"clients", "chantiers", "devis", "lignes_devis", "produits_alias", "poses",
                      "factures", "lignes_facture", "ecritures_compta", "anomalies"}
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_schema_postgresql_adapte_seulement_pour_serial():
    original = run_all.SCHEMA_PATH.read_text(encoding="utf-8")
    assert original.count("SERIAL PRIMARY KEY") == 6  # 5 tables + la mention en commentaire
    adapte = run_all.schema_sqlite()
    assert "SERIAL PRIMARY KEY" not in adapte
    assert adapte == original.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY")


def test_identifiants_texte(con):
    assert _un(con, "SELECT COUNT(*) FROM clients WHERE id NOT LIKE 'CLI-___'") == 0
    assert _un(con, "SELECT COUNT(*) FROM chantiers WHERE id NOT LIKE 'CHA-___'") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE id NOT LIKE 'D2026-___'") == 0


def test_doublons_DOUBLON_supprimes_et_traces(con):
    assert _un(con, "SELECT COUNT(*) FROM devis") == 95             # 101 lignes - 3 vides - 3 DOUBLON
    ignorees = con.execute("SELECT ligne_source FROM anomalies WHERE action = 'ignoree' "
                           "AND probleme LIKE 'doublon :%' ORDER BY ligne_source").fetchall()
    assert [l for (l,) in ignorees] == [30, 39, 45]
    assert _un(con, "SELECT COUNT(*) FROM anomalies WHERE probleme = 'ligne vide'") == 3


def test_doublon_interrogatif_garde_et_signale(con):
    garde = _un(con, "SELECT COUNT(*) FROM devis WHERE remarque = 'doublon ?'")
    signales = _un(con, "SELECT COUNT(*) FROM anomalies a JOIN devis d ON d.id = a.id_cible "
                        "WHERE d.remarque = 'doublon ?' AND a.champ = 'remarque' AND a.action = 'a_verifier'")
    assert garde == 15 and signales == 15


def test_statuts_du_contrat(con):
    statuts = dict(con.execute("SELECT statut, COUNT(*) FROM devis GROUP BY statut").fetchall())
    assert set(statuts) <= set(STATUTS)
    assert statuts == {"signe": 30, "envoye": 30, "inconnu": 22, "refuse": 7, "brouillon": 6}
    assert _un(con, "SELECT statut FROM devis WHERE statut_source = 'relancé 2x' LIMIT 1") == "envoye"


def test_tva_en_pourcentage_et_rien_de_deduit(con):
    assert {r[0] for r in con.execute("SELECT DISTINCT taux_tva FROM devis WHERE taux_tva IS NOT NULL")} == {5.5, 10, 20}
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE taux_tva IS NULL") == 20
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE taux_tva_source = '?' AND taux_tva IS NOT NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE taux_tva IS NULL AND total_ttc IS NOT NULL") == 0


def test_relances_selon_le_contrat(con):
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE nb_relances_source IS NULL "
                    "AND statut_source NOT LIKE 'relanc%' AND nb_relances IS NOT NULL") == 0
    assert _un(con, "SELECT nb_relances FROM devis WHERE id = 'D2026-013'") == 1   # colonne « x », statut 2x
    assert _un(con, "SELECT nb_relances FROM devis WHERE id = 'D2026-022'") == 2   # colonne vide, statut 2x


def test_dates_envoi_et_totaux(con):
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE statut IN ('envoye', 'signe', 'refuse') "
                    "AND (date_envoi IS NULL OR date_envoi <> date_creation)") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE statut IN ('brouillon', 'inconnu') "
                    "AND date_envoi IS NOT NULL") == 0
    ligne = con.execute("SELECT id, numero_origine, date_creation, date_creation_source, total_ht, total_ht_source, "
                        "taux_tva, taux_tva_source, total_tva, total_ttc, statut FROM devis "
                        "WHERE id = 'D2026-003'").fetchone()
    assert ligne == ("D2026-003", "D2026-003", "2026-11-10", "10/11", 8330, "8 330€", 10, "10%", 833, 9163, "signe")


def test_pas_de_lignes_de_devis_pour_le_suivi(con):
    assert _un(con, "SELECT COUNT(*) FROM lignes_devis") == 0


def test_clients_et_chantiers(con):
    assert _un(con, "SELECT COUNT(*) FROM clients") == 12
    assert _un(con, "SELECT COUNT(*) FROM clients WHERE ville IS NOT NULL") == 0
    assert _un(con, "SELECT nom_source FROM clients WHERE nom = 'Mme Pasquier'") == "MME PASQUIER | Mme Pasquier"
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE chantier_id IS NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM chantiers WHERE etage_sans_ascenseur") == 9
    assert _un(con, "SELECT COUNT(*) FROM chantiers WHERE etage_sans_ascenseur = 0") == 0


def test_poses(con):
    assert _un(con, "SELECT COUNT(*) FROM poses") == 109
    jours = {r[0] for r in con.execute("SELECT DISTINCT jour FROM poses")}
    assert jours == {"lundi", "mardi", "mercredi", "jeudi", "vendredi"}
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE client_id IS NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE heures_reelles IS NULL") == 17


def test_compta_sens_non_corrige(con):
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta") == 219
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta WHERE libelle LIKE '%avoir' AND debit IS NOT NULL") == 28
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta WHERE devis_id IS NOT NULL") == 0


def test_anomalies_au_format_du_contrat(con):
    colonnes = [r[1] for r in con.execute("PRAGMA table_info(anomalies)")]
    assert colonnes == ["id", "fichier_source", "ligne_source", "table_cible", "id_cible", "champ",
                        "valeur_brute", "probleme", "action"]
    assert {r[0] for r in con.execute("SELECT DISTINCT action FROM anomalies")} == {"ignoree", "corrigee", "a_verifier"}
    assert _un(con, "SELECT COUNT(*) FROM anomalies WHERE probleme LIKE '%converti%'") == 0


def test_execution_reproductible(sortie, tmp_path):
    second = run_all.executer(RAW_DIR, tmp_path / "clean")
    for nom in ("rapport_qualite.md", "devis.csv", "anomalies.csv", "poses.csv", "clients.csv"):
        assert (second.parent / nom).read_bytes() == (sortie["db"].parent / nom).read_bytes()


def test_rapport_sans_date(sortie):
    texte = (sortie["db"].parent / "rapport_qualite.md").read_text(encoding="utf-8")
    assert not re.search(r"202[0-9]-[01][0-9]-[0-3][0-9]T", texte)
    assert "## 5. À vérifier à la main" in texte


def test_ecriture_dans_raw_refusee():
    with pytest.raises(ValueError):
        run_all.executer(RAW_DIR, RAW_DIR / "clean")
