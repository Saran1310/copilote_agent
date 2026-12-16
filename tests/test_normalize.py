"""Tests des fonctions pures de normalisation (src/ingest/normalize.py)."""

from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from src.ingest.normalize import (
    choisir_forme_canonique,
    cle_reference,
    cle_texte,
    date_inversion_possible,
    date_iso_semaine,
    decouper_equipe,
    decouper_liste,
    est_vide,
    format_date,
    identifiant,
    nom_jour,
    normaliser_numero,
    normaliser_statut,
    parse_date,
    parse_jour,
    parse_montant,
    parse_nombre_fr,
    parse_oui_non,
    parse_relances,
    parse_semaine,
    parse_pourcentage,
    parse_tva,
    STATUTS,
    texte_brut,
    titre_fr,
    type_client,
)


@pytest.mark.parametrize("valeur", [None, "", "   ", float("nan"), np.nan, pd.NA, pd.NaT])
def test_est_vide_vrai(valeur):
    assert est_vide(valeur)


@pytest.mark.parametrize("valeur", ["x", 0, 0.0, "0", False])
def test_est_vide_faux(valeur):
    assert not est_vide(valeur)


@pytest.mark.parametrize("brute, attendu", [
    (None, None),
    ("8 330€", "8 330€"),
    (7920, "7920"),
    (np.int64(12), "12"),
    (8.0, "8"),
    (379.44, "379.44"),
    (datetime(2026, 11, 28), "2026-11-28 00:00:00"),
])
def test_texte_brut(brute, attendu):
    assert texte_brut(brute) == attendu


# --- Nombres -----------------------------------------------------------------

@pytest.mark.parametrize("brute, attendu", [
    ("8 330€", 8330.0),
    ("8600 €", 8600.0),
    ("16 845€", 16845.0),
    ("1 470,00 €", 1470.0),
    ("1 470,00 €", 1470.0),   # espaces fines insécables
    ("~2150", 2150.0),
    ("2,5 h", 2.5),
    ("5.5%", 5.5),
    ("2910", 2910.0),
    (7920, 7920.0),
    (np.int64(1780), 1780.0),
    (379.44, 379.44),
])
def test_parse_nombre_fr(brute, attendu):
    assert parse_nombre_fr(brute) == pytest.approx(attendu)


@pytest.mark.parametrize("brute", [None, "", "?", "abc", "12 €  34,5,6", True])
def test_parse_nombre_fr_illisible(brute):
    assert parse_nombre_fr(brute) is None


def test_parse_montant_arrondit_au_centime():
    assert parse_montant("710,404 €") == 710.4
    assert parse_montant(None) is None


@pytest.mark.parametrize("brute, attendu", [("5,5%", 5.5), ("25,0%", 25.0), ("8", 8.0), ("0,0%", 0.0), ("?", None)])
def test_parse_pourcentage(brute, attendu):
    assert parse_pourcentage(brute) == attendu


@pytest.mark.parametrize("brute, attendu", [
    ("5,5 RGE", (5.5, True)),
    ("5,5", (5.5, False)),
    ("5.5%", (5.5, False)),
    ("10%", (10.0, False)),
    ("10", (10.0, False)),
    ("20", (20.0, False)),
    (20, (20.0, False)),
    (0.2, (20.0, False)),
    ("rge 5,5", (5.5, True)),
    ("?", (None, None)),
    ("", (None, None)),
    (None, (None, None)),
])
def test_parse_tva(brute, attendu):
    assert parse_tva(brute) == attendu


@pytest.mark.parametrize("brute, attendu", [("Oui", True), ("non", False), ("NON", False), ("peut-être", None), (None, None)])
def test_parse_oui_non(brute, attendu):
    assert parse_oui_non(brute) is attendu


# --- Numéros, statuts, relances --------------------------------------------------

@pytest.mark.parametrize("brute, attendu", [
    ("D2026-001", "D2026-001"),
    ("D2", "D2026-002"),
    ("D26", "D2026-026"),
    ("2026/7", "D2026-007"),
    ("2026/15", "D2026-015"),
    ("d2026-7", "D2026-007"),
    (" D 45 ", "D2026-045"),
])
def test_normaliser_numero(brute, attendu):
    assert normaliser_numero(brute) == attendu


@pytest.mark.parametrize("brute", [None, "", "X12", "F2026-001", "2026-7"])
def test_normaliser_numero_non_reconnu(brute):
    assert normaliser_numero(brute) is None


@pytest.mark.parametrize("brute, attendu", [
    ("signé", ("signe", None)),
    ("SIGNE", ("signe", None)),
    ("ok", ("signe", None)),
    ("envoyé", ("envoye", None)),
    ("en attente", ("envoye", None)),
    ("perdu", ("refuse", None)),
    ("à refaire", ("brouillon", None)),
    ("relancé 2x", ("envoye", 2)),
    ("Relancé 3 x", ("envoye", 3)),
    ("relancé", ("envoye", None)),
    (None, ("inconnu", None)),
    ("", ("inconnu", None)),
    ("bizarre", ("inconnu", None)),
])
def test_normaliser_statut(brute, attendu):
    assert normaliser_statut(brute) == attendu


def test_statuts_toujours_dans_la_liste_du_contrat():
    for brut in ("signé", "ok", "relancé 2x", "perdu", "à refaire", "", "bizarre", "en attente"):
        assert normaliser_statut(brut)[0] in STATUTS


@pytest.mark.parametrize("brute, attendu", [(None, None), ("", None), ("x", 1), ("X", 1), ("oui", 1), ("2", 2), (2, 2), ("?", None), ("-1", None)])
def test_parse_relances(brute, attendu):
    assert parse_relances(brute) == attendu


# --- Dates -------------------------------------------------------------------

@pytest.mark.parametrize("brute, attendu", [
    (datetime(2026, 11, 28), date(2026, 11, 28)),
    (pd.Timestamp("2026-07-18"), date(2026, 7, 18)),
    ("11/10", date(2026, 10, 11)),
    ("15/07", date(2026, 7, 15)),
    ("17-10-26", date(2026, 10, 17)),
    ("17/02/2026", date(2026, 2, 17)),
    ("20261022", date(2026, 10, 22)),
    ("2026-12-31", date(2026, 12, 31)),
])
def test_parse_date(brute, attendu):
    assert parse_date(brute) == attendu


@pytest.mark.parametrize("brute", [None, "", "31/02", "32/01/2026", "demain", "11/10/26/1"])
def test_parse_date_invalide(brute):
    assert parse_date(brute) is None


def test_parse_date_annee_par_defaut():
    assert parse_date("01/03", annee=2025) == date(2025, 3, 1)


@pytest.mark.parametrize("brute, attendu", [
    (datetime(2026, 1, 1), "excel"), ("11/10", "nn/nn"), ("17-10-26", "nn-nn-nn"), ("17/02/2026", "nn/nn/aaaa"),
])
def test_format_date(brute, attendu):
    assert format_date(brute) == attendu


@pytest.mark.parametrize("jour, attendu", [
    (date(2026, 8, 1), True), (date(2026, 11, 6), True), (date(2026, 5, 5), False), (date(2026, 11, 28), False),
])
def test_date_inversion_possible(jour, attendu):
    assert date_inversion_possible(jour) is attendu


@pytest.mark.parametrize("brute, attendu", [("S2", 2), ("s49", 49), ("S 12", 12), ("12", 12), ("S54", None), ("x", None), (None, None)])
def test_parse_semaine(brute, attendu):
    assert parse_semaine(brute) == attendu


@pytest.mark.parametrize("brute, attendu", [
    ("lun", 1), ("lundi", 1), ("mar", 2), ("Mardi", 2), ("mer", 3), ("jeu", 4), ("ven", 5), ("ma", None), ("xyz", None), (None, None),
])
def test_parse_jour(brute, attendu):
    assert parse_jour(brute) == attendu


def test_date_iso_semaine():
    # La semaine ISO 1 de 2026 commence le lundi 29 décembre 2025.
    assert date_iso_semaine(2026, 1, 1) == date(2025, 12, 29)
    assert date_iso_semaine(2026, 2, 3) == date(2026, 1, 7)
    assert date_iso_semaine(2026, 49, 2) == date(2026, 12, 1)
    assert date_iso_semaine(2026, None, 2) is None
    assert date_iso_semaine(2026, 2, None) is None


# --- Texte, clients, listes ----------------------------------------------------

def test_cle_texte_ignore_casse_accents_espaces():
    assert cle_texte("  MME  Bértrand-Lemoine ") == cle_texte("Mme Bertrand-Lemoine")
    assert cle_texte(None) is None


@pytest.mark.parametrize("brute, attendu", [
    ("MME BERTRAND-LEMOINE", "Mme Bertrand-Lemoine"),
    ("M. ET MME GAUDIN", "M. et Mme Gaudin"),
    ("SCI LES TILLEULS", "SCI Les Tilleuls"),
])
def test_titre_fr(brute, attendu):
    assert titre_fr(brute) == attendu


def test_forme_canonique_prefere_la_forme_non_majuscule():
    assert choisir_forme_canonique(["MME PASQUIER", "Mme Pasquier", "MME PASQUIER"]) == "Mme Pasquier"


def test_forme_canonique_si_tout_est_en_majuscules():
    assert choisir_forme_canonique(["M. DROUET"]) == "M. Drouet"


def test_forme_canonique_reproductible_en_cas_egalite():
    assert choisir_forme_canonique(["Angers ", "angers"]) == choisir_forme_canonique(["angers", "Angers"])


def test_forme_canonique_sans_variante():
    with pytest.raises(ValueError):
        choisir_forme_canonique([None, ""])


@pytest.mark.parametrize("nom, attendu", [
    ("Mme Pasquier", "particulier"), ("M. Rouxel", "particulier"), ("M. et Mme Gaudin", "particulier"),
    ("Copro. Résidence du Lac", "copropriete"), ("Mairie de Saint-Sylvain", "collectivite"),
    ("SCI Les Tilleuls", "sci"), ("Société X", None),
])
def test_type_client(nom, attendu):
    assert type_client(nom) == attendu


def test_decouper_liste():
    assert decouper_liste("Porte d'entrée alu, Fenêtre alu 1 vantail,  Volet battant bois ") == [
        "Porte d'entrée alu", "Fenêtre alu 1 vantail", "Volet battant bois"]
    assert decouper_liste(None) == []


@pytest.mark.parametrize("brute, attendu", [
    ("Kevin + Théo", ["Kevin", "Théo"]), ("Bruno", ["Bruno"]), ("intérim", ["intérim"]), (None, []),
])
def test_decouper_equipe(brute, attendu):
    assert decouper_equipe(brute) == attendu


@pytest.mark.parametrize("brute, attendu", [
    ("lun", "lundi"), ("lundi", "lundi"), ("Mardi", "mardi"), ("mar", "mardi"), ("mer", "mercredi"),
    ("jeu", "jeudi"), ("ven", "vendredi"), ("xx", None), (None, None),
])
def test_nom_jour(brute, attendu):
    assert nom_jour(brute) == attendu


def test_identifiant():
    assert identifiant("CLI", 7) == "CLI-007"
    assert identifiant("CHA", 123) == "CHA-123"


@pytest.mark.parametrize("texte", ["FENPVC2V", "FEN PVC 2V", "FEN-PVC-2V", "fen-pvc-2v", " Fen PVC 2V "])
def test_cle_reference_ignore_espaces_et_ponctuation(texte):
    assert cle_reference(texte) == "fenpvc2v"


def test_cle_reference_designation():
    assert cle_reference("Porte-fenêtre PVC") == cle_reference("PORTE FENETRE PVC") == "portefenetrepvc"
    assert cle_reference(None) is None
