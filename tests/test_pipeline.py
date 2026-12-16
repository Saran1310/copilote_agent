"""Test de bout en bout : pipeline complet sur les vrais fichiers de data/raw.

Les sorties vont dans un dossier temporaire : data/clean n'est pas touché.
"""

import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

from src.ingest import run_all
from src.ingest.common import FICHIERS, FICHIERS_MANUELS, MANUAL_DIR, RAW_DIR, empreinte, trouver_dossier, \
    trouver_fichier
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


def test_schema_postgresql_adapte_seulement_par_les_traductions():
    original = run_all.SCHEMA_PATH.read_text(encoding="utf-8")
    assert original.count("SERIAL PRIMARY KEY") == 6  # 5 tables + la mention en commentaire
    attendu = original
    for postgres, sqlite in run_all.TRADUCTIONS_SQLITE.items():
        attendu = attendu.replace(postgres, sqlite)
    adapte = run_all.schema_sqlite()
    assert adapte == attendu
    assert "SERIAL" not in adapte and "now()" not in adapte and "INTERVAL" not in adapte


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


def test_ecriture_dans_manual_refusee():
    with pytest.raises(ValueError):
        run_all.executer(RAW_DIR, MANUAL_DIR / "clean")


# --- Étape 3 : CSV du graphe et produits_alias ------------------------------------

import csv  # noqa: E402


def _graphe(sortie, nom):
    with open(sortie["db"].parent / "graphe" / f"{nom}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_graphe_colonnes_du_contrat(sortie):
    attendues = {
        "produits": ["ref", "nom", "categorie", "dimensions_standard", "prix_achat_ht", "coef_marge", "prix_vente_ht",
                     "temps_pose_h", "taux_horaire_pose_ht", "coef_thermique", "source", "catalogue", "fournisseur_id"],
        "fournisseurs": ["id", "nom", "catalogue"],
        "regles": ["id", "type", "libelle", "condition", "seuil", "taux_tva", "majoration_pct", "mention_obligatoire",
                   "source", "age_min_logement", "travaux_energetiques"],
        "accords": ["id", "fournisseur_id", "actif", "remise_pct", "date_fin", "note"],
    }
    for nom, colonnes in attendues.items():
        assert list(_graphe(sortie, nom)[0]) == colonnes


def test_graphe_produits(sortie):
    produits = _graphe(sortie, "produits")
    catalogues = [p["catalogue"] for p in produits]
    assert len(produits) == 22 and catalogues.count("referentiel") == 14 and catalogues.count("bruno") == 8
    assert {p["ref"] for p in produits} >= {"PVC-OSCILLO-015", "AGENC-BIBLIO-12", "FEN-PVC-2V"}  # refs telles quelles
    baie = next(p for p in produits if p["ref"] == "KL-BAIE-ALU-02")
    assert (baie["prix_vente_ht"], baie["temps_pose_h"], baie["fournisseur_id"]) == ("1470", "4.5", "KLINE")
    for p in produits:
        if p["catalogue"] == "bruno":  # seulement ref, nom, catégorie, prix et fournisseur (contrat §3)
            assert p["coef_marge"] == p["temps_pose_h"] == p["source"] == ""
            assert p["fournisseur_id"] in {"FENETRALU", "KPRO", "MENUIZOUEST"}


def test_graphe_fournisseurs_regles_accords(sortie):
    fournisseurs = {f["id"]: f for f in _graphe(sortie, "fournisseurs")}
    assert set(fournisseurs) == {"KLINE", "DECEUNINCK", "BUBENDORFF", "SOMFYBUBENDORFF", "MILLETPORTESFENETRES",
                                 "ATELIERMICHELFABRICATION", "FENETRALU", "KPRO", "MENUIZOUEST"}
    assert fournisseurs["KPRO"]["nom"] == "Kpro" and fournisseurs["KPRO"]["catalogue"] == "bruno"

    regles = _graphe(sortie, "regles")
    types = [r["type"] for r in regles]
    assert (types.count("RGE"), types.count("TVA"), types.count("MAJORATION")) == (4, 2, 3)
    rge = next(r for r in regles if r["id"] == "RGE-FEN-01")
    assert rge["taux_tva"] == "5.5"
    assert next(r for r in regles if r["id"] == "MAJ-CHNT-DEPOSE-07")["majoration_pct"] == "25"
    assert next(r for r in regles if r["id"] == "MAJ-CHNT-DEPOSE-07")["seuil"] == "N/A"  # pas vidé par pandas

    accords = {a["id"]: a for a in _graphe(sortie, "accords")}
    assert set(accords) == {"ACC-KLINE", "ACC-DECEUNINCK", "ACC-BUBENDORFF", "ACC-SOMFYBUBENDORFF",
                            "ACC-MILLETPORTESFENETRES"}
    assert accords["ACC-KLINE"]["remise_pct"] == "8" and accords["ACC-KLINE"]["actif"] == "true"
    assert accords["ACC-MILLETPORTESFENETRES"]["actif"] == "false"
    assert set(accords[a]["fournisseur_id"] for a in accords) <= set(fournisseurs)


def test_produits_alias_toutes_les_ecritures_de_bruno(con, sortie):
    refs_bruno = {p["ref"] for p in _graphe(sortie, "produits") if p["catalogue"] == "bruno"}
    assert {r[0] for r in con.execute("SELECT DISTINCT produit_ref FROM produits_alias")} == refs_bruno
    for ref, nom in [(p["ref"], p["nom"]) for p in _graphe(sortie, "produits") if p["catalogue"] == "bruno"]:
        assert _un(con, f"SELECT produit_ref FROM produits_alias WHERE alias = '{ref}'") == ref
        assert _un(con, f"SELECT produit_ref FROM produits_alias WHERE alias = '{nom.replace(chr(39), chr(39) * 2)}'") == ref
    # chaque ouvrage du suivi et du planning a une écriture connue
    assert _un(con, "SELECT COUNT(*) FROM poses WHERE ouvrage NOT IN (SELECT alias FROM produits_alias)") == 0
    assert _un(con, "SELECT prix_vente_ht_source FROM produits_alias WHERE alias = 'PE-ALU'") == "~2150"


# --- Étape 4 : vues du tableau de bord ---------------------------------------------

def test_vues_presentes(con):
    vues = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'view'")}
    assert vues == {"v_tableau_de_bord", "v_devis_sans_reponse"}


def test_tableau_de_bord(con):
    con.row_factory = sqlite3.Row
    try:
        tdb = dict(con.execute("SELECT * FROM v_tableau_de_bord").fetchone())
    finally:
        con.row_factory = None
    assert tdb["nb_devis"] == 95
    assert (tdb["nb_signe"], tdb["nb_envoye"], tdb["nb_refuse"], tdb["nb_brouillon"], tdb["nb_inconnu"],
            tdb["nb_a_valider"]) == (30, 30, 7, 6, 22, 0)
    assert tdb["taux_signature"] == pytest.approx(30 / 37)  # signés / (signés + refusés)
    assert tdb["ca_prevu_ht"] == _un(con, "SELECT SUM(total_ht) FROM devis WHERE statut = 'envoye'")
    assert tdb["ca_signe_ht"] == _un(con, "SELECT SUM(total_ht) FROM devis WHERE statut = 'signe'")


def test_taux_signature_sans_signe_ni_refuse_est_nul():
    base = sqlite3.connect(":memory:")
    base.executescript(run_all.schema_sqlite())
    base.execute("INSERT INTO devis (id, numero_origine, statut, total_ht) VALUES ('D1', 'D1', 'envoye', 100)")
    assert base.execute("SELECT taux_signature, ca_prevu_ht FROM v_tableau_de_bord").fetchone() == (None, 100)


def test_devis_sans_reponse_depuis_15_jours():
    base = sqlite3.connect(":memory:")
    base.executescript(run_all.schema_sqlite())
    aujourd_hui = date.today()
    cas = [("D1", "envoye", 15, None), ("D2", "envoye", 14, None), ("D3", "signe", 40, None),
           ("D4", "envoye", 30, aujourd_hui.isoformat()), ("D5", "envoye", None, None)]
    for id_, statut, jours, reponse in cas:
        envoi = None if jours is None else (aujourd_hui - timedelta(days=jours)).isoformat()
        base.execute("INSERT INTO devis (id, numero_origine, statut, date_envoi, date_reponse) VALUES (?,?,?,?,?)",
                     (id_, id_, statut, envoi, reponse))
    assert base.execute("SELECT id, jours_sans_reponse FROM v_devis_sans_reponse").fetchall() == [("D1", 15)]


def test_devis_sans_reponse_dans_la_base(con):
    limite = (date.today() - timedelta(days=15)).isoformat()
    attendus = {r[0] for r in con.execute(
        "SELECT id FROM devis WHERE statut = 'envoye' AND date_reponse IS NULL AND date_envoi <= ?", (limite,))}
    lignes = con.execute("SELECT id, client, jours_sans_reponse FROM v_devis_sans_reponse").fetchall()
    assert {r[0] for r in lignes} == attendus
    assert all(r[1] and r[2] >= 15 for r in lignes)


# --- Étape 5 : vieux devis PDF ------------------------------------------------------

def _extraites(sortie):
    with open(sortie["db"].parent / "devis_pdf" / "lignes_extraites.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_pdf_aucun_rattachement_par_deduction(con):
    # Aucun des 5 PDF n'a un numéro du suivi avec le même client : lignes_devis reste vide.
    assert _un(con, "SELECT COUNT(*) FROM lignes_devis") == 0
    rattachement = con.execute(
        "SELECT fichier_source, id_cible, probleme FROM anomalies WHERE table_cible = 'lignes_devis' "
        "AND champ = 'devis_id' AND action = 'a_verifier' ORDER BY fichier_source").fetchall()
    assert [(f, i) for f, i, _ in rattachement] == [
        ("devis_Pasquier_3.pdf", "D2026-099"), ("devis_Pasquier_5.pdf", "D2026-018"),
        ("devis_Saint-Sylvain_4.pdf", "D98"), ("devis_Tilleuls_1.pdf", "DV90"), ("devis_Tilleuls_2.pdf", "DV31")]
    assert rattachement[1][2].endswith("D2026-018 (Mme Pasquier)")  # numéro connu, autre client


def test_pdf_lignes_extraites(sortie):
    lignes = _extraites(sortie)
    assert len(lignes) == 20 and all(l["devis_id"] == "" for l in lignes)
    poses = [l for l in lignes if l["type_ligne"] == "pose"]
    assert [(l["designation"], l["total_ht"], l["unite"]) for l in poses] == [
        ("Pose et dépose", "780", "h"), ("Pose et dépose", "780", "h"), ("Pose et dépose", "780", "h"),
        ("Pose et dépose", "1200", "h"), ("Pose incluse ?", "", "h")]
    produits = [l for l in lignes if l["type_ligne"] == "produit"]
    assert all(l["produit_ref"] and l["unite"] == "u" for l in produits)
    baie = next(l for l in produits if l["produit_ref"] == "BAIE-ALU-240")
    assert (baie["quantite"], baie["prix_unitaire_ht"], baie["total_ht"], baie["total_ht_source"]) == \
        ("4", "2380", "9520", "9 520.00 €")  # lu à la bonne hauteur (pdftotext le décale)
    for fichier in {l["fichier"] for l in lignes}:  # la somme des lignes égale le total HT de chaque PDF
        assert sum(float(l["total_ht"] or 0) for l in lignes if l["fichier"] == fichier) in \
            {14865, 3450, 7740, 8322, 17055}


def test_pdf_incoherences(con):
    lignes = con.execute("SELECT fichier_source, probleme FROM anomalies "
                         "WHERE fichier_source LIKE '%.pdf' AND champ <> 'devis_id'").fetchall()
    assert ("devis_Pasquier_3.pdf", "TTC différent de HT + TVA : 15682.58 € attendus") in lignes
    assert ("devis_Tilleuls_2.pdf", "ligne sans montant (pose peut-être incluse)") in lignes
    attestation = {f for f, p in lignes if p.startswith("TVA réduite avec attestation non fournie")}
    assert attestation == {"devis_Pasquier_3.pdf", "devis_Saint-Sylvain_4.pdf"}
    assert sum(p.startswith("nom du fichier différent du client") for _, p in lignes) == 5
    assert not any(p.startswith("prix unitaire différent") for _, p in lignes)


def test_pdf_empreintes_dans_le_rapport(sortie):
    texte = (sortie["db"].parent / "rapport_qualite.md").read_text(encoding="utf-8")
    assert texte.count("04-Devis-anciens/devis_") == 5


def _vue_a_l_instant(instant_utc: str) -> sqlite3.Connection:
    """Base vide dont les vues voient « maintenant » = instant_utc (comme 'now', qui est en UTC)."""
    schema = run_all.schema_sqlite()
    assert schema.count("date('now', 'localtime'") == 2
    base = sqlite3.connect(":memory:")
    base.executescript(schema.replace("date('now', 'localtime'", f"date('{instant_utc}', 'localtime'"))
    return base


@pytest.mark.parametrize("instant_utc", ["2026-12-14 22:59:59", "2026-12-14 23:00:00", "2026-12-14 23:30:00",
                                         "2026-12-15 00:00:00", "2026-12-15 00:30:00"])
def test_devis_sans_reponse_autour_de_minuit(instant_utc):
    """La vue compte les jours à l'heure locale, comme date.today() côté Python."""
    instant = datetime.fromisoformat(instant_utc).replace(tzinfo=timezone.utc)
    jour_local = instant.astimezone().date()
    base = _vue_a_l_instant(instant_utc)
    for id_, jours in [("D15", 15), ("D14", 14)]:
        envoi = (jour_local - timedelta(days=jours)).isoformat()
        base.execute("INSERT INTO devis (id, numero_origine, statut, date_envoi) VALUES (?, ?, 'envoye', ?)",
                     (id_, id_, envoi))
    assert base.execute("SELECT id, jours_sans_reponse FROM v_devis_sans_reponse").fetchall() == [("D15", 15)]


@pytest.mark.skipif(datetime(2026, 12, 14, 23, 30, tzinfo=timezone.utc).astimezone().date() != date(2026, 12, 15),
                    reason="la machine n'est pas à l'heure de Paris (UTC+1 en décembre)")
def test_devis_sans_reponse_apres_minuit_a_paris():
    """23 h 30 UTC = 0 h 30 à Paris le lendemain : un devis du 30/11 a 15 jours, pas 14."""
    base = _vue_a_l_instant("2026-12-14 23:30:00")
    base.execute("INSERT INTO devis (id, numero_origine, statut, date_envoi) "
                 "VALUES ('D1', 'D1', 'envoye', '2026-11-30')")
    assert base.execute("SELECT id, jours_sans_reponse FROM v_devis_sans_reponse").fetchall() == [("D1", 15)]


def test_graphe_categories_des_produits_de_bruno(sortie):
    produits = _graphe(sortie, "produits")
    categories = {p["ref"]: p["categorie"] for p in produits if p["catalogue"] == "bruno"}
    assert categories == {
        "FEN-PVC-2V": "Fenêtres PVC", "PF-PVC": "Fenêtres PVC", "FEN-ALU-1V": "Fenêtres Alu",
        "FEN-BOIS-2V": "Fenêtres Bois", "BAIE-ALU-240": "Baies Vitrées", "PE-ALU": "Portes d'entrée",
        "VR-ELEC": "Volets Roulants", "VB-BOIS": "Volets Battants",
    }
    # Mêmes libellés que le référentiel, sauf la catégorie nouvelle « Volets Battants ».
    du_referentiel = {p["categorie"] for p in produits if p["catalogue"] == "referentiel"}
    assert set(categories.values()) - du_referentiel == {"Volets Battants"}


# --- Ticket #37 : factures fournisseurs saisies à la main ----------------------------

FACTURES = ["FA4288", "F-1123", "F-9694", "FA5369", "2026/5758", "FA9615"]


def test_factures_chargees(con):
    lignes = con.execute("SELECT id, fournisseur, date_facture, montant_ht, montant_ht_source, taux_tva, "
                         "confiance_ocr, fichier_source FROM factures").fetchall()
    assert [l[0] for l in lignes] == FACTURES
    assert lignes[0] == ("FA4288", "KPRO Menuiseries", "2026-01-27", 9371.72, "9371.72", 20, 1.0,
                         "scan_DOC_20260156.jpg")
    assert {l[6] for l in lignes} == {1.0}
    assert _un(con, "SELECT COUNT(*) FROM lignes_facture") == 19
    assert con.execute("SELECT ref_fournisseur, quantite, prix_unitaire_ht FROM lignes_facture "
                       "WHERE facture_id = 'F-1123' ORDER BY id").fetchall() == [
        ("BAIE ALU 240", 8, 1548.72), ("FEN BOIS 2V", 1, 499.47), ("PF PVC", 4, 598.8)]


def test_factures_totaux_justes(con):
    # Saisie vérifiée : somme des lignes = HT, HT × 20 % = TVA, HT + TVA = TTC, sans écart.
    ecarts = con.execute("""
        SELECT f.id FROM factures f JOIN lignes_facture l ON l.facture_id = f.id
        GROUP BY f.id
        HAVING ABS(ROUND(SUM(l.quantite * l.prix_unitaire_ht), 2) - f.montant_ht) > 0.005
            OR ABS(ROUND(f.montant_ht * 0.2, 2) - f.montant_tva) > 0.005
            OR ABS(ROUND(f.montant_ht + f.montant_tva, 2) - f.montant_ttc) > 0.005""").fetchall()
    assert ecarts == []


def test_factures_anomalies(con):
    lignes = con.execute("SELECT id_cible, probleme, action FROM anomalies "
                         "WHERE fichier_source = 'factures_saisies.csv'").fetchall()
    assert {a for _, _, a in lignes} == {"a_verifier"}
    absentes = [i for i, p, _ in lignes if p == "facture absente de l'export compta"]
    assert sorted(absentes) == sorted(FACTURES)
    marques = ", ".join("?" for _ in FACTURES)
    assert con.execute(f"SELECT COUNT(*) FROM ecritures_compta WHERE piece_ref IN ({marques})",
                       FACTURES).fetchone()[0] == 0
    autres = sorted((i, p) for i, p, _ in lignes if p != "facture absente de l'export compta")
    assert autres == [
        ("2026/5758", "paiement noté avant la date de la facture : facture du 01/09"),
        ("FA5369", "mention manuscrite « voir avoir » : avoir à rapprocher"),
        ("FA9615", "mention manuscrite « voir avoir » : avoir à rapprocher"),
    ]
    assert _un(con, "SELECT valeur_brute FROM anomalies WHERE id_cible = '2026/5758' "
                    "AND champ = 'mention_manuscrite'") == "payé chq 12/03"


def test_produits_alias_refs_des_factures(con):
    lues = {r[0]: r[1] for r in con.execute(
        "SELECT alias, produit_ref FROM produits_alias WHERE source = 'facture'")}
    assert lues == {"FENPVC2V": "FEN-PVC-2V", "FEN PVC 2V": "FEN-PVC-2V", "PF PVC": "PF-PVC",
                    "PFPVC": "PF-PVC", "FEN BOIS 2V": "FEN-BOIS-2V", "BAIE ALU 240": "BAIE-ALU-240",
                    "VBBOIS": "VB-BOIS"}
    # Toutes les réfs lues sur les factures sont rattachées à une réf de Bruno.
    assert _un(con, "SELECT COUNT(*) FROM lignes_facture WHERE ref_fournisseur NOT IN "
                    "(SELECT alias FROM produits_alias)") == 0
    assert _un(con, "SELECT COUNT(*) FROM produits_alias") == 23


def test_fichiers_saisis_dans_le_rapport_et_intacts(sortie):
    texte = (sortie["db"].parent / "rapport_qualite.md").read_text(encoding="utf-8")
    for nom in FICHIERS_MANUELS.values():
        assert f"manual/{nom}" in texte
        assert empreinte(MANUAL_DIR / nom) in texte


def test_factures_fichier_source_nom_exact_du_scan(con):
    dossier = trouver_dossier("factures_scans", RAW_DIR)
    sur_disque = {p.name for p in dossier.iterdir()}
    noms = [r[0] for r in con.execute("SELECT fichier_source FROM factures")]
    assert len(noms) == 6 and set(noms) <= sur_disque
    abimes = sorted(n for n in noms if "\u2560" in n)
    assert abimes == ["scan_Nume\u2560\u00fcrisation_20260392.jpg", "scan_Nume\u2560\u00fcrisation_20260695.jpg"]
    signales = con.execute("SELECT fichier_source, id_cible, valeur_brute, action FROM anomalies "
                           "WHERE champ = 'fichier_source' AND table_cible = 'factures' ORDER BY id_cible").fetchall()
    assert signales == [(abimes[1], "2026/5758", abimes[1], "a_verifier"),
                        (abimes[0], "F-9694", abimes[0], "a_verifier")]


def test_nom_abime_dans_le_rapport(sortie):
    texte = (sortie["db"].parent / "rapport_qualite.md").read_text(encoding="utf-8")
    section = texte.split("## 5.")[1].split("## 6.")[0]
    assert section.count("### scan_Nume\u2560\u00fcrisation_") == 2
    assert "nom du scan abîmé au dézippage (accent), fichier non renommé" in section
