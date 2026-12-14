"""Test de bout en bout : pipeline complet sur les vrais fichiers de data/raw.

Les sorties vont dans un dossier temporaire : data/clean et data/manual ne sont pas touchés.
"""

import sqlite3

import pytest

from src.ingest import run_all
from src.ingest.common import FICHIERS, RAW_DIR, empreinte, trouver_fichier
from src.ingest.normalize import STATUTS


@pytest.fixture(scope="module")
def sortie(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("pipeline")
    empreintes = {cle: empreinte(trouver_fichier(cle)) for cle in FICHIERS}
    chemin_db = run_all.executer(RAW_DIR, dossier / "clean", dossier / "manual")
    return {"dossier": dossier, "db": chemin_db, "empreintes": empreintes}


@pytest.fixture(scope="module")
def con(sortie):
    connexion = sqlite3.connect(sortie["db"])
    yield connexion
    connexion.close()


def _un(con, requete):
    return con.execute(requete).fetchone()[0]


def test_fichiers_bruts_inchanges(sortie):
    assert {cle: empreinte(trouver_fichier(cle)) for cle in FICHIERS} == sortie["empreintes"]


def test_livrables_produits(sortie):
    clean = sortie["dossier"] / "clean"
    assert (clean / "rapport_qualite.md").exists()
    assert (clean / "devis.csv").exists() and (clean / "anomalies.csv").exists()
    assert (sortie["dossier"] / "manual" / "fournisseur_alias.csv").exists()


def test_cles_etrangeres_valides(con):
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_devis_lignes_et_doublons(con):
    assert _un(con, "SELECT COUNT(*) FROM devis") == 98          # 101 lignes - 3 vides
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE doublon_de IS NOT NULL") == 3
    assert _un(con, "SELECT COUNT(*) FROM v_devis") == 95
    assert _un(con, "SELECT COUNT(*) FROM anomalies WHERE description = 'Ligne vide ignorée'") == 3


def test_devis_valeurs_normalisees(con):
    statuts = {r[0] for r in con.execute("SELECT DISTINCT statut FROM devis")}
    assert statuts <= set(STATUTS)
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE numero NOT LIKE 'D2026-___'") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE date_devis NOT LIKE '2026-__-__'") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE taux_tva NOT IN (0.055, 0.1, 0.2)") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE montant_ht IS NULL") == 0


def test_devis_rien_n_est_deduit(con):
    # TVA « ? » ou vide -> NULL, statut vide -> inconnu, valeur brute conservée.
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE taux_tva IS NULL") == 22
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE tva_source = '?' AND taux_tva IS NOT NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM devis WHERE statut = 'inconnu'") == 23
    assert _un(con, "SELECT statut || '/' || nb_relances FROM devis WHERE statut_source = 'relancé 2x' LIMIT 1") == "envoye/2"


def test_exemples_concrets(con):
    ligne = con.execute("SELECT numero, numero_source, date_devis, date_source, montant_ht, montant_source, "
                        "taux_tva, tva_source, statut FROM devis WHERE ligne_source = 5").fetchone()
    assert ligne == ("D2026-003", "D2026-003", "2026-11-10", "10/11", 8330, "8 330€", 0.1, "10%", "signe")


def test_poses(con):
    assert _un(con, "SELECT COUNT(*) FROM poses") == 109
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE date_pose IS NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE heures_reelles IS NULL") == 17
    assert _un(con, "SELECT COUNT(*) FROM pose_poseurs pp JOIN poses p USING (pose_id) "
                    "WHERE p.equipe_source = 'Kevin + Théo'") == 26


def test_compta_sens_non_corrige(con):
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta") == 219
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta WHERE est_avoir AND debit IS NOT NULL") == 28
    assert _un(con, "SELECT COUNT(*) FROM ecritures_compta WHERE journal = 'VE' AND client_id IS NULL") == 0


def test_referentiel(con):
    assert _un(con, "SELECT prix_vente_ht FROM produits WHERE ref = 'KL-BAIE-ALU-02'") == 1470
    assert _un(con, "SELECT prix_vente_ht_source FROM produits WHERE ref = 'KL-BAIE-ALU-02'") == "1 470,00 €"
    assert _un(con, "SELECT taux_tva FROM regles WHERE code_regle = 'RGE-FEN-01'") == 0.055
    assert _un(con, "SELECT taux_remise FROM accords a JOIN fournisseurs f USING (fournisseur_id) "
                    "WHERE f.nom = 'K-Line'") == 0.08


def test_alias_non_rattaches_par_defaut(con):
    assert _un(con, "SELECT COUNT(*) FROM fournisseur_alias") == 9
    assert _un(con, "SELECT COUNT(*) FROM fournisseur_alias WHERE fournisseur_id IS NOT NULL") == 0


def test_tous_les_ouvrages_ont_un_produit(con):
    assert _un(con, "SELECT COUNT(*) FROM devis_ouvrages WHERE produit_id IS NULL") == 0
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE produit_id IS NULL") == 0


def test_execution_reproductible(sortie, tmp_path):
    second = run_all.executer(RAW_DIR, tmp_path / "clean", tmp_path / "manual")
    premier_rapport = (sortie["db"].parent / "rapport_qualite.md").read_text(encoding="utf-8")
    assert (second.parent / "rapport_qualite.md").read_text(encoding="utf-8") == premier_rapport
    for nom in ("devis.csv", "anomalies.csv", "poses.csv"):
        assert (second.parent / nom).read_bytes() == (sortie["db"].parent / nom).read_bytes()


def test_ecriture_dans_raw_refusee(tmp_path):
    with pytest.raises(ValueError):
        run_all.executer(RAW_DIR, RAW_DIR / "clean", tmp_path / "manual")
