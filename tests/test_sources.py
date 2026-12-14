"""Tests des règles propres à chaque source (compta, devis, alias fournisseurs)."""

import pandas as pd
import pytest

from src.ingest import compta, devis, referentiel
from src.ingest.common import JournalAnomalies


# --- Compta ------------------------------------------------------------------

@pytest.mark.parametrize("libelle, attendu", [
    ("KPRO avoir", ("KPRO", True)),
    ("FENETRALU fact", ("FENETRALU", False)),
    ("MENUIZ OUEST avoir", ("MENUIZ OUEST", True)),
    ("Point P", ("Point P", False)),
    ("Leroy", ("Leroy", False)),
    (None, (None, False)),
])
def test_parse_libelle_achat(libelle, attendu):
    assert compta.parse_libelle_achat(libelle) == attendu


@pytest.mark.parametrize("libelle, attendu", [
    ("Fact Mme Pasquier", "Mme Pasquier"),
    ("Fact Copro. Résidence du Lac", "Copro. Résidence du Lac"),
    ("VIR CLIENT", None),
])
def test_parse_libelle_vente(libelle, attendu):
    assert compta.parse_libelle_vente(libelle) == attendu


@pytest.mark.parametrize("libelle, attendu", [
    ("VIR CLIENT", "debit"), ("VIR CLIENT ?", "debit"), ("URSSAF", "credit"), ("LOYER ATELIER", "credit"), ("AUTRE", None),
])
def test_sens_banque_attendu(libelle, attendu):
    assert compta.sens_banque_attendu(libelle) == attendu


def test_lire_compta_latin1_saute_le_commentaire(tmp_path):
    fichier = tmp_path / "export.csv"
    contenu = ("# DONNÉES FICTIVES\r\n"
               "JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit\r\n"
               "VE;20261022;706000;Prestations de services;F2026-001;Fact Mme Bérénice;;7525,08\r\n"
               "AC;20260623;607000;Achats marchandises;FA2284;KPRO avoir;3503,91;\r\n")
    fichier.write_bytes(contenu.encode("latin-1"))
    log = JournalAnomalies()
    ecritures = compta.extraire(fichier, log)

    assert ecritures["ligne_source"].tolist() == [3, 4]
    vente, achat = ecritures.iloc[0], ecritures.iloc[1]
    assert vente["credit"] == 7525.08 and vente["credit_source"] == "7525,08"
    assert vente["client_source"] == "Mme Bérénice"
    assert vente["date_ecriture"] == "2026-10-22"
    assert achat["est_avoir"] and achat["fournisseur_alias"] == "KPRO"
    assert achat["debit"] == 3503.91  # sens non corrigé…
    descriptions = log.dataframe()["description"].tolist()
    assert "Avoir fournisseur au débit (attendu au crédit)" in descriptions  # …mais signalé


# --- Devis : doublons ----------------------------------------------------------

def _devis(**colonnes):
    base = {
        "devis_id": [1, 2, 3],
        "ligne_source": [10, 11, 12],
        "numero": ["D2026-001", "D2026-001", "D2026-002"],
        "numero_source": ["D2026-001", "D1", "D2"],
        "date_devis": ["2026-01-01"] * 3,
        "client_cle": ["mme a"] * 3,
        "ville_cle": ["angers"] * 3,
        "objet_cle": ["porte"] * 3,
        "montant_ht": [100.0, 100.0, 100.0],
        "taux_tva": [0.1, 0.1, None],
        "statut": ["signe"] * 3,
        "relance_source": [None, "x", None],
        "remarque": [None, "DOUBLON", None],
    }
    base.update(colonnes)
    return pd.DataFrame(base)


def test_marquer_doublons_conserve_toutes_les_lignes():
    log = JournalAnomalies()
    resultat = devis.marquer_doublons(_devis(), log)
    assert len(resultat) == 3
    assert resultat["doublon_de"].tolist()[1] == 1
    assert pd.isna(resultat["doublon_de"].tolist()[0]) and pd.isna(resultat["doublon_de"].tolist()[2])
    assert log.dataframe()["type_anomalie"].tolist() == ["doublon"]


def test_marquer_doublons_valeurs_absentes_egales():
    donnees = _devis(taux_tva=[None, None, 0.2])
    resultat = devis.marquer_doublons(donnees)
    assert resultat["doublon_de"].tolist()[1] == 1


def test_doublon_possible_signale_sans_marquer():
    donnees = _devis(numero=["D2026-001", "D2026-005", "D2026-002"], ville_cle=["angers", "brissac", "trelaze"],
                     montant_ht=[100.0, 100.0, 999.0])
    log = JournalAnomalies()
    resultat = devis.marquer_doublons(donnees, log)
    devis.signaler_doublons_possibles(resultat, log)
    assert resultat["doublon_de"].isna().all()
    anomalies = log.dataframe()
    possibles = anomalies[anomalies["description"].str.startswith("Doublon possible")]
    assert sorted(possibles["ligne_source"]) == [10, 11]
    assert possibles["a_trancher"].all()


# --- Alias fournisseurs --------------------------------------------------------

def test_alias_csv_cree_puis_preserve_la_saisie_manuelle(tmp_path):
    chemin = tmp_path / "fournisseur_alias.csv"
    fournisseurs = pd.DataFrame({"fournisseur_id": [1, 2], "nom": ["K-Line", "Deceuninck"]})

    csv = referentiel.lire_ou_creer_alias({"KPRO": {"compta"}, "Leroy": {"compta"}}, chemin)
    assert chemin.exists() and set(csv["alias"]) == {"KPRO", "Leroy"}
    assert (csv["fournisseur"] == "").all()

    # Saisie manuelle, puis nouvel alias rencontré.
    saisie = csv.copy()
    saisie.loc[saisie["alias"] == "KPRO", "fournisseur"] = "K-Line"
    saisie.to_csv(chemin, sep=";", index=False, encoding="utf-8-sig")
    csv = referentiel.lire_ou_creer_alias({"KPRO": {"compta"}, "kpro": {"tarifs_perso"}}, chemin)
    assert csv.set_index("alias").loc["KPRO", "fournisseur"] == "K-Line"
    assert set(csv["alias"]) == {"KPRO", "Leroy", "kpro"}

    log = JournalAnomalies()
    table = referentiel.resoudre_alias(csv, {"KPRO": {"compta"}, "kpro": {"tarifs_perso"}}, fournisseurs, log)
    ids = dict(zip(table["alias"], table["fournisseur_id"]))
    assert ids["KPRO"] == 1
    assert pd.isna(ids["kpro"]) and pd.isna(ids["Leroy"])  # jamais deviné
    assert (log.dataframe()["description"].str.startswith("Alias fournisseur à rattacher")).sum() == 2


def test_alias_vers_fournisseur_inconnu_signale(tmp_path):
    csv = pd.DataFrame({"alias": ["KPRO"], "fournisseur": ["K-Lyne"], "vu_dans": ["compta"]})
    fournisseurs = pd.DataFrame({"fournisseur_id": [1], "nom": ["K-Line"]})
    log = JournalAnomalies()
    table = referentiel.resoudre_alias(csv, {"KPRO": {"compta"}}, fournisseurs, log)
    assert table["fournisseur_id"].isna().all()
    assert log.dataframe()["type_anomalie"].tolist() == ["incoherence"]


def test_journal_refuse_un_type_inconnu():
    with pytest.raises(ValueError):
        JournalAnomalies().ajouter("devis", "bizarre", "x")
