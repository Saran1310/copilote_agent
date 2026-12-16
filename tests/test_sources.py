"""Tests des règles propres à chaque source (compta, devis, référentiel) et du journal."""

from datetime import date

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


# --- Graphe et produits_alias --------------------------------------------------

from src.ingest import graphe  # noqa: E402


@pytest.mark.parametrize("nom, attendu", [
    ("K-Line", "KLINE"), ("Deceuninck", "DECEUNINCK"), ("Somfy / Bubendorff", "SOMFYBUBENDORFF"),
    ("Millet Portes & Fenêtres", "MILLETPORTESFENETRES"), ("Atelier Michel (Fabrication)", "ATELIERMICHELFABRICATION"),
    ("FenêtrAlu", "FENETRALU"), ("Menuiz'Ouest", "MENUIZOUEST"), ("kpro", "KPRO"),
])
def test_id_fournisseur(nom, attendu):
    assert graphe.id_fournisseur(nom) == attendu


def test_id_accord_selon_le_contrat():
    assert graphe.id_accord("K-Line") == "ACC-KLINE"
    assert graphe.id_accord("Somfy / Bubendorff") == "ACC-SOMFYBUBENDORFF"


def test_kpro_et_kline_restent_distincts():
    assert graphe.id_fournisseur("Kpro") != graphe.id_fournisseur("K-Line")


def _produits_bruno():
    return pd.DataFrame([
        {"ref": "FEN-PVC-2V", "nom": "Fenêtre PVC 2 vantaux", "catalogue": "bruno", "prix_achat_ht": 379.44,
         "prix_vente_ht": 612.0, "prix_vente_ht_source": "612"},
        {"ref": "KL-FEN-ALU-01", "nom": "Fenêtre 2 vantaux ouvrant caché", "catalogue": "referentiel",
         "prix_achat_ht": 420.0, "prix_vente_ht": 609.0, "prix_vente_ht_source": "609,00 €"},
    ])


def test_produits_alias_ref_et_designation_avec_prix():
    table = graphe.construire_produits_alias(_produits_bruno(), [], JournalAnomalies())
    assert set(table["alias"]) == {"FEN-PVC-2V", "Fenêtre PVC 2 vantaux"}  # pas le référentiel
    assert set(table["produit_ref"]) == {"FEN-PVC-2V"}
    assert (table["prix_vente_ht"] == 612.0).all()


def test_produits_alias_variante_rattachee_ou_signalee():
    journal = JournalAnomalies()
    ecritures = [("FENETRE PVC 2 VANTAUX", "suivi", 4, "suivi.xlsx"), ("Fenêtre PVC 2 vantaux", "suivi", 5, "suivi.xlsx"),
                 ("Baie inconnue", "suivi", 6, "suivi.xlsx")]
    table = graphe.construire_produits_alias(_produits_bruno(), ecritures, journal).set_index("alias")
    assert table.loc["FENETRE PVC 2 VANTAUX", "source"] == "suivi"
    assert table.loc["FENETRE PVC 2 VANTAUX", "produit_ref"] == "FEN-PVC-2V"
    assert pd.isna(table.loc["FENETRE PVC 2 VANTAUX", "prix_vente_ht"])
    assert table.loc["Fenêtre PVC 2 vantaux", "source"] == "tarifs_perso"  # la première source garde la ligne
    assert "Baie inconnue" not in table.index
    assert journal.dataframe()["valeur_brute"].tolist() == ["Baie inconnue"]


@pytest.mark.parametrize("valeur, attendu", [(1470.0, "1470"), (5.5, "5.5"), (379.44, "379.44"), (True, "true"),
                                             (False, "false"), (None, ""), ("N/A", "N/A")])
def testtexte_csv_graphe(valeur, attendu):
    assert graphe.texte_csv(valeur) == attendu


# --- Vieux devis PDF ----------------------------------------------------------------

from src.ingest import devis_pdf  # noqa: E402
from src.ingest.common import RAW_DIR, trouver_dossier  # noqa: E402
from src.ingest.normalize import cle_reference  # noqa: E402

PDFS = sorted(trouver_dossier("devis_pdf", RAW_DIR).glob("*.pdf"), key=lambda p: p.name)


@pytest.mark.parametrize("texte, attendu", [
    ("3 x Porte-fenêtre PVC", ("3", "Porte-fenêtre PVC")), ("1 x Porte d'entrée alu", ("1", "Porte d'entrée alu")),
    ("Pose et dépose", (None, "Pose et dépose")), ("Pose incluse ?", (None, "Pose incluse ?")),
])
def test_decouper_ligne_pdf(texte, attendu):
    assert devis_pdf.decouper_ligne(texte) == attendu


def test_est_pose():
    assert devis_pdf.est_pose("Pose et dépose") and devis_pdf.est_pose("Pose incluse ?")
    assert not devis_pdf.est_pose("Porte-fenêtre PVC")


def test_analyser_par_position_et_non_par_ordre():
    """Le montant est celui de la même hauteur, même si le texte arrive dans un autre ordre."""
    elements = [(50, 40, "ATELIERS MICHEL"), (380, 49, "DEVIS n° D7"), (380, 67, "Client : M. Hamon"),
                (380, 81, "Angers"), (50, 139, "3 x Porte-fenêtre PVC"), (50, 157, "Pose incluse ?"),
                (536, 157, "-"), (492, 139, "2 670.00 €"), (300, 187, "Total HT 2670.00"),
                (300, 202, "TVA 10% 267.00"), (300, 217, "TTC 2937.00"),
                (50, 803, "DONNÉES FICTIVES · exercice pédagogique")]
    pdf = devis_pdf.analyser(sorted(elements, key=lambda e: (e[1], e[0])))
    assert (pdf["numero"], pdf["client"], pdf["ville"]) == ("D7", "M. Hamon", "Angers")
    assert (pdf["total_ht"], pdf["tva"], pdf["ttc"], pdf["attestation"]) == ("2670.00", ("10%", "267.00"),
                                                                             "2937.00", None)
    assert [(l["texte"], l["montant"]) for l in pdf["lignes"]] == [("3 x Porte-fenêtre PVC", "2 670.00 €"),
                                                                  ("Pose incluse ?", "-")]


SUIVI_TEST = {"D2026-018": "Mme Pasquier", "D2026-007": "M. HAMON"}


@pytest.mark.parametrize("numero, client, attendu, debut", [
    ("D7", "M. Hamon", "D2026-007", None),                       # même règle que le suivi, client identique
    ("D2026-018", "Mairie de Saint-Sylvain", None, "numéro du PDF présent dans le suivi pour un autre client"),
    ("D98", "M. Le Goff", None, "numéro du PDF absent du suivi"),
    ("DV31", "M. Rouxel", None, "numéro du PDF au format inconnu"),
])
def test_rattachement_sans_deduction(numero, client, attendu, debut):
    devis_id, probleme = devis_pdf._rattacher({"numero": numero, "client": client}, SUIVI_TEST)
    assert devis_id == attendu
    assert (probleme is None) if debut is None else probleme.startswith(debut)


def _pdf_test(**changements):
    pdf = {"numero": "D7", "client": "M. Hamon", "ville": "Angers", "total_ht": "2670.00",
           "tva": ("10%", "267.00"), "ttc": "2937.00", "attestation": None,
           "lignes": [{"ordre": 1, "texte": "3 x Porte-fenêtre PVC", "montant": "2 670.00 €"}]}
    pdf.update(changements)
    return pdf


def _problemes(pdf, fichier="devis_Hamon_1.pdf", total_suivi=None):
    journal = JournalAnomalies()
    refs = {cle_reference("Porte-fenêtre PVC"): "PF-PVC"}
    lignes = devis_pdf.construire(pdf, fichier, None, refs, {"PF-PVC": 890.0}, journal)
    devis_pdf.controler_totaux(pdf, lignes, fichier, journal, total_suivi)
    return lignes, journal.dataframe()["probleme"].tolist()


def test_pdf_coherent_sans_anomalie():
    lignes, problemes = _problemes(_pdf_test())
    assert problemes == []
    ligne = lignes[0]
    assert (ligne["type_ligne"], ligne["produit_ref"], ligne["quantite"], ligne["unite"],
            ligne["prix_unitaire_ht"], ligne["total_ht"], ligne["taux_tva"]) == ("produit", "PF-PVC", 3, "u",
                                                                                890.0, 2670.0, 10.0)


def test_pdf_incoherences_signalees_sans_correction():
    pdf = _pdf_test(total_ht="2700.00", tva=("5.5%", "150.00"), ttc="3000.00", attestation="NON FOURNIE",
                    lignes=[{"ordre": 1, "texte": "3 x Porte-fenêtre PVC", "montant": "2 700.00 €"},
                            {"ordre": 2, "texte": "Pose incluse ?", "montant": "-"}])
    lignes, problemes = _problemes(pdf, fichier="devis_Tilleuls_1.pdf", total_suivi=2500.0)
    assert set(problemes) == {
        "prix unitaire différent du tarif perso : 890.00 € au tarif",
        "ligne sans montant (pose peut-être incluse)",
        "total HT différent du suivi : 2500.00 € au suivi",
        "montant de TVA différent de total HT × taux : 148.50 € attendus",
        "TTC différent de HT + TVA : 2850.00 € attendus",
        "TVA réduite avec attestation non fournie : 5.5%",
        "nom du fichier différent du client du PDF : Tilleuls",
    }
    assert lignes[0]["total_ht"] == 2700.0 and lignes[0]["prix_unitaire_ht"] == 900.0  # rien n'est corrigé
    assert (lignes[1]["type_ligne"], lignes[1]["unite"], lignes[1]["total_ht"]) == ("pose", "h", None)


def test_pdf_somme_des_lignes():
    _, problemes = _problemes(_pdf_test(total_ht="3000.00", tva=("10%", "300.00"), ttc="3300.00"))
    assert problemes == ["somme des lignes différente du total HT : 2670.00 €"]


def test_extraire_rattache_si_numero_et_client_concordent():
    produits = pd.DataFrame([{"ref": r, "nom": n, "catalogue": "bruno", "prix_vente_ht": p} for r, n, p in [
        ("VB-BOIS", "Volet battant bois", 380.0), ("VR-ELEC", "Volet roulant électrique", 495.0),
        ("FEN-ALU-1V", "Fenêtre alu 1 vantail", 540.0), ("PE-ALU", "Porte d'entrée alu", 2150.0)]])
    devis = pd.DataFrame([{"id": "D2026-099", "client_source": "MME BERTRAND-LEMOINE", "total_ht": 14865.0}])
    pasquier_3 = [p for p in PDFS if p.name == "devis_Pasquier_3.pdf"]
    journal = JournalAnomalies()
    extraites = devis_pdf.extraire(pasquier_3, devis, produits, journal)
    table = devis_pdf.lignes_devis(extraites)
    assert len(table) == 5 and set(table["devis_id"]) == {"D2026-099"}
    assert table["type_ligne"].tolist() == ["produit"] * 4 + ["pose"]
    assert "devis_id" not in journal.dataframe()["champ"].tolist()


def test_produit_de_bruno_sans_categorie_refuse():
    ref = {
        "produits": pd.DataFrame([{"ref": "NOUVEAU-01", "nom": "Produit inconnu", "catalogue": "bruno",
                                   "fournisseur": "Kpro"}]),
        "accords": pd.DataFrame(columns=["fournisseur", "actif", "remise_pct", "date_fin", "note"]),
        "regles": pd.DataFrame(columns=graphe.COLONNES["regles"]),
    }
    with pytest.raises(ValueError, match="NOUVEAU-01"):
        graphe.construire(ref)


# --- Factures fournisseurs (saisies à la main) ----------------------------------------

from src.ingest import factures  # noqa: E402


def _saisie(lignes_csv: str) -> pd.DataFrame:
    lignes = [l.split(";") for l in lignes_csv.strip().splitlines()]
    df = pd.DataFrame(lignes[1:], columns=lignes[0]).map(lambda v: v or None)
    df["ligne_source"] = range(2, len(df) + 2)
    return df


FACTURES_TEST = """id;fournisseur;date_facture;montant_ht;montant_tva;montant_ttc;taux_tva;fichier_source;mention_manuscrite
F1;KPRO Menuiseries;2026-09-01;1000.00;200.00;1200.00;20;scan_1.jpg;payé chq 12/03
F2;MENUIZ'OUEST;2026-03-17;500.00;100.00;600.00;20;scan_2.jpg;PAYÉ
F3;FENÊTRALU SAS;2026-04-27;300.00;66.00;360.00;20;scan_3.jpg;voir avoir"""
LIGNES_TEST = """facture_id;ref_fournisseur;designation;quantite;prix_unitaire_ht
F1;FENPVC2V;Fenêtre PVC 2 vantaux;2;500.00
F2;PF PVC;Porte-fenêtre PVC;1;500.00
F3;VBBOIS;Volet battant bois;1;290.00
F9;VR-ELEC;Volet roulant électrique;1;495.00"""


def _factures_test(pieces_compta=frozenset({"F1", "F2", "F3"})):
    journal = JournalAnomalies()
    table, lignes = factures.construire(_saisie(FACTURES_TEST), _saisie(LIGNES_TEST), "f.csv", "l.csv", journal)
    factures.controler(table, lignes, set(pieces_compta), "f.csv", journal)
    return table, lignes, journal.dataframe()


def test_factures_valeurs_et_valeurs_brutes():
    table, lignes, _ = _factures_test()
    f1 = table.set_index("id").loc["F1"]
    assert (f1["montant_ht"], f1["montant_ht_source"], f1["taux_tva"], f1["date_facture"], f1["confiance_ocr"]) == \
        (1000.0, "1000.00", 20.0, "2026-09-01", 1.0)
    assert lignes["facture_id"].tolist() == ["F1", "F2", "F3"]  # F9 : facture inconnue, écartée
    assert lignes.loc[0, "quantite"] == 2.0 and lignes.loc[0, "prix_unitaire_ht_source"] == "500.00"


def test_factures_controles():
    _, _, anomalies = _factures_test()
    trouvees = set(zip(anomalies["id_cible"], anomalies["probleme"], anomalies["action"]))
    assert trouvees == {
        ("F9", "ligne rattachée à une facture inconnue", "ignoree"),
        ("F1", "paiement noté avant la date de la facture : facture du 01/09", "a_verifier"),
        ("F3", "somme des lignes différente du montant HT : 290.00 €", "a_verifier"),
        ("F3", "TVA différente de HT × 20 % : 60.00 € attendus", "a_verifier"),
        ("F3", "TTC différent de HT + TVA : 366.00 € attendus", "a_verifier"),
        ("F3", "mention manuscrite « voir avoir » : avoir à rapprocher", "a_verifier"),
    }  # F2 « PAYÉ » : rien à signaler


def test_factures_absentes_de_la_compta():
    _, _, anomalies = _factures_test(pieces_compta={"F2"})
    absentes = anomalies[anomalies["probleme"] == "facture absente de l'export compta"]
    assert sorted(absentes["id_cible"]) == ["F1", "F3"]


@pytest.mark.parametrize("mention, annee, attendu", [
    ("payé chq 12/03", 2026, date(2026, 3, 12)), ("PAYÉ", 2026, None), ("payé 31/02", 2026, None),
])
def test_date_mention(mention, annee, attendu):
    assert factures.date_mention(mention, annee) == attendu


def test_paiement_apres_la_facture_sans_anomalie():
    table = pd.DataFrame([{"id": "F1", "montant_ht": None, "montant_tva": None, "montant_ttc": None,
                           "taux_tva": None, "montant_ht_source": None, "montant_tva_source": None,
                           "montant_ttc_source": None, "taux_tva_source": None, "date_facture": "2026-03-01",
                           "mention_manuscrite": "payé chq 12/03", "ligne_source": 2}])
    lignes = pd.DataFrame([{"facture_id": "F1", "quantite": 1.0, "prix_unitaire_ht": 1.0}])
    journal = JournalAnomalies()
    factures.controler(table, lignes, {"F1"}, "f.csv", journal)
    assert len(journal) == 0


def test_ecritures_produits_des_factures():
    _, lignes, _ = _factures_test()
    assert factures.ecritures_produits(lignes, "l.csv")[:2] == [
        ("FENPVC2V", "facture", 2, "l.csv"), ("Fenêtre PVC 2 vantaux", "facture", 2, "l.csv")]


def test_produits_alias_refs_de_facture_sans_espaces_ni_tirets():
    journal = JournalAnomalies()
    ecritures = [("FENPVC2V", "facture", 2, "l.csv"), ("FEN PVC 2V", "facture", 3, "l.csv")]
    table = graphe.construire_produits_alias(_produits_bruno(), ecritures, journal).set_index("alias")
    assert table.loc["FENPVC2V", "produit_ref"] == table.loc["FEN PVC 2V", "produit_ref"] == "FEN-PVC-2V"
    assert set(table.loc[["FENPVC2V", "FEN PVC 2V"], "source"]) == {"facture"}
    assert len(journal) == 0


# --- Noms des scans de factures ---------------------------------------------------------

ABIME = "scan_Nume\u2560\u00fcrisation_20260392.jpg"   # « é » décomposé, relu en CP437 au dézippage


@pytest.fixture
def scans(tmp_path):
    for nom in ("scan_DOC_20260156.jpg", ABIME):
        (tmp_path / nom).write_bytes(b"jpg")
    return tmp_path


def test_nom_repare_zip():
    assert factures.nom_repare_zip(ABIME) == "scan_Numérisation_20260392.jpg"
    assert factures.nom_repare_zip("scan_DOC_20260156.jpg") is None


def test_trouver_scan_par_numero(scans):
    assert factures.trouver_scan("scan_Numérisation_20260392.jpg", scans) == ABIME
    assert factures.trouver_scan("scan_DOC_20260156.jpg", scans) == "scan_DOC_20260156.jpg"


def test_trouver_scan_introuvable_ou_ambigu(scans):
    with pytest.raises(FileNotFoundError, match="20269999"):
        factures.trouver_scan("scan_DOC_20269999.jpg", scans)
    (scans / "scan_IMG_20260156.jpg").write_bytes(b"jpg")
    with pytest.raises(FileNotFoundError, match="2 fichier"):
        factures.trouver_scan("scan_DOC_20260156.jpg", scans)
    with pytest.raises(ValueError, match="pas de numéro"):
        factures.trouver_scan("scan.jpg", scans)


def test_rattacher_scans_nom_exact_et_signalement(scans):
    table = pd.DataFrame([{"id": "F1", "fichier_source": "scan_DOC_20260156.jpg", "ligne_source": 2},
                          {"id": "F2", "fichier_source": "scan_Numérisation_20260392.jpg", "ligne_source": 3}])
    journal = JournalAnomalies()
    sortie = factures.rattacher_scans(table, scans, journal)
    assert sortie["fichier_source"].tolist() == ["scan_DOC_20260156.jpg", ABIME]
    assert table.loc[1, "fichier_source"] == "scan_Numérisation_20260392.jpg"  # entrée non modifiée
    anomalies = journal.dataframe()
    assert anomalies[["fichier_source", "id_cible", "champ", "valeur_brute", "action"]].values.tolist() == [
        [ABIME, "F2", "fichier_source", ABIME, "a_verifier"]]
    assert anomalies.loc[0, "probleme"] == ("nom du scan abîmé au dézippage (accent), fichier non renommé : "
                                            "nom d'origine scan_Numérisation_20260392.jpg")
