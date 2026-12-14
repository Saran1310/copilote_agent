"""Tests des règles propres à chaque source (compta, devis, référentiel) et du journal."""

import pandas as pd
import pytest

from src.ingest import compta, devis, referentiel
from src.ingest.common import JournalAnomalies, NotesLigne


# --- Journal des anomalies -------------------------------------------------------

def test_journal_aux_colonnes_du_contrat():
    journal = JournalAnomalies()
    journal.ajouter("f.xlsx", "TVA inconnue (?)", "a_verifier", ligne=7, table="devis", id_cible="D2026-005",
                    champ="taux_tva", brute="?")
    df = journal.dataframe()
    assert list(df.columns) == ["fichier_source", "ligne_source", "table_cible", "id_cible", "champ",
                                "valeur_brute", "probleme", "action"]
    assert df.iloc[0]["action"] == "a_verifier" and df.iloc[0]["id_cible"] == "D2026-005"


def test_journal_refuse_une_action_inconnue():
    with pytest.raises(ValueError):
        JournalAnomalies().ajouter("f", "x", "supprimee")


def test_conversions_comptees_sans_etre_des_anomalies():
    journal = JournalAnomalies()
    for brute in ("8 330€", "890€", "1 224€", "2 920€"):
        journal.compter("f.xlsx", "total_ht", "montant texte converti", brute, 1)
    assert len(journal) == 0
    conversions = journal.conversions()
    assert conversions.iloc[0]["nb"] == 4
    assert conversions.iloc[0]["exemples"].count("→") == 3  # 3 exemples au plus


def test_notes_ligne_reportees_avec_valeurs_par_defaut():
    notes, journal = NotesLigne(), JournalAnomalies()
    notes.ajouter("f.xlsx", "TVA absente", "a_verifier", champ="taux_tva")
    notes.reporter(journal, ligne=4, table="devis", id_cible="D2026-002")
    ligne = journal.dataframe().iloc[0]
    assert (ligne["ligne_source"], ligne["id_cible"], ligne["champ"]) == (4, "D2026-002", "taux_tva")


# --- Compta ------------------------------------------------------------------

@pytest.mark.parametrize("libelle, attendu", [
    ("KPRO avoir", ("KPRO", True)),
    ("FENETRALU fact", ("FENETRALU", False)),
    ("MENUIZ OUEST avoir", ("MENUIZ OUEST", True)),
    ("Point P", ("Point P", False)),
    (None, (None, False)),
])
def test_parse_libelle_achat(libelle, attendu):
    assert compta.parse_libelle_achat(libelle) == attendu


@pytest.mark.parametrize("libelle, attendu", [
    ("Fact Mme Pasquier", "Mme Pasquier"), ("Fact Copro. Résidence du Lac", "Copro. Résidence du Lac"),
    ("VIR CLIENT", None),
])
def test_parse_libelle_vente(libelle, attendu):
    assert compta.parse_libelle_vente(libelle) == attendu


@pytest.mark.parametrize("libelle, attendu", [
    ("VIR CLIENT", "debit"), ("VIR CLIENT ?", "debit"), ("URSSAF", "credit"), ("AUTRE", None),
])
def test_sens_banque_attendu(libelle, attendu):
    assert compta.sens_banque_attendu(libelle) == attendu


def test_compta_latin1_crlf_sens_signale_pas_corrige(tmp_path):
    fichier = tmp_path / "export.csv"
    contenu = ("# DONNÉES FICTIVES\r\n"
               "JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit\r\n"
               "VE;20261022;706000;Prestations de services;F2026-001;Fact Mme Bérénice;;7525,08\r\n"
               "AC;20260623;607000;Achats marchandises;FA2284;KPRO avoir;3503,91;\r\n"
               "BQ;20260228;512000;Banque;REL9;VIR CLIENT;896,36;896,36\r\n")
    fichier.write_bytes(contenu.encode("latin-1"))
    journal = JournalAnomalies()
    ecritures = compta.extraire(fichier, journal)

    assert ecritures["ligne_source"].tolist() == [3, 4, 5]
    vente, achat = ecritures.iloc[0], ecritures.iloc[1]
    assert (vente["credit"], vente["credit_source"], vente["date_ecriture"]) == (7525.08, "7525,08", "2026-10-22")
    assert vente["client_source"] == "Mme Bérénice"
    assert achat["debit"] == 3503.91 and pd.isna(achat["credit"])  # sens non corrigé…
    anomalies = journal.dataframe().set_index("id_cible")
    assert anomalies.loc["FA2284", "probleme"] == "avoir fournisseur passé au débit comme un achat"  # …mais signalé
    assert anomalies.loc["REL9", "probleme"].startswith("débit et crédit remplis")
    assert set(journal.dataframe()["action"]) == {"a_verifier"}


# --- Devis : doublons ----------------------------------------------------------

def _ligne(ligne, numero, remarque=None, montant=100.0, ville="angers", client="mme a"):
    return {"ligne_source": ligne, "id": numero, "numero_origine": numero, "date_creation": "2026-01-01",
            "client_cle": client, "ville_cle": ville, "objet_cle": "porte", "total_ht": montant,
            "taux_tva": 10.0, "statut": "signe", "remarque": remarque}


def test_supprimer_doublons_retire_seulement_les_lignes_DOUBLON():
    journal = JournalAnomalies()
    lignes = [_ligne(29, "D2026-026"), _ligne(30, "D2026-026", "DOUBLON"), _ligne(31, "D2026-027")]
    gardees, jumelles = devis.supprimer_doublons(lignes, journal, "suivi.xlsx")
    assert [l["ligne_source"] for l in gardees] == [29, 31]
    assert jumelles == {29: 30}
    trace = journal.dataframe().iloc[0]
    assert (trace["action"], trace["ligne_source"], trace["id_cible"]) == ("ignoree", 30, "D2026-026")
    assert "identique à la ligne 29" in trace["probleme"]


def test_supprimer_doublons_refuse_un_id_en_double_non_marque():
    with pytest.raises(ValueError):
        devis.supprimer_doublons([_ligne(10, "D2026-001"), _ligne(11, "D2026-001", montant=5.0)],
                                 JournalAnomalies(), "suivi.xlsx")


def test_doublon_possible_et_remarque_doublon_signales_sans_suppression():
    table = pd.DataFrame([
        _ligne(10, "D2026-008", ville="beaucouze"),
        _ligne(97, "D2026-089", "doublon ?", ville="avrille"),
        _ligne(16, "D2026-014", "doublon ?", montant=6300.0, client="m. rouxel"),
    ])
    journal = JournalAnomalies()
    devis.signaler_doublons_possibles(table, {}, journal, "suivi.xlsx")
    anomalies = journal.dataframe().set_index("id_cible")
    assert anomalies.loc["D2026-008", "probleme"].endswith("que D2026-089")
    assert "doublon ?" in anomalies.loc["D2026-089", "probleme"]
    assert anomalies.loc["D2026-014", "probleme"].startswith("doublon ? signalé par Bruno : aucune ligne")
    assert set(anomalies["action"]) == {"a_verifier"}


# --- Référentiel -------------------------------------------------------------

@pytest.mark.parametrize("brut, attendu", [
    ("Kpro (nouveau tarif?)", "Kpro"), ("kpro", "kpro"), ("Menuiz'Ouest", "Menuiz'Ouest"), (None, None),
])
def test_nom_fournisseur_bruno(brut, attendu):
    assert referentiel.nom_fournisseur_bruno(brut) == attendu
