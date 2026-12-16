"""Pipeline complet : sources brutes -> data/clean/ateliers_michel.db + CSV + rapport.

Usage (depuis la racine du dépôt) : python -m src.ingest.run_all

Étapes :
  1. lecture et normalisation de chaque source (référentiel, devis, vieux devis PDF, poses, compta,
     factures saisies à la main dans data/manual) ;
  2. construction des clients (CLI-001…), chantiers (CHA-001…) et de produits_alias ;
  3. écriture de la base (db/schema.sql), d'un CSV par table, des CSV du graphe
     (data/clean/graphe/), des lignes lues dans les PDF (data/clean/devis_pdf/) et de rapport_qualite.md ;
  4. vérification que les fichiers de data/raw et data/manual n'ont pas changé.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from . import compta, devis, devis_pdf, factures, graphe, poses, rapport, referentiel
from .common import CLEAN_DIR, DB_NAME, FICHIERS, FICHIERS_MANUELS, MANUAL_DIR, RAW_DIR, SCHEMA_PATH, \
    JournalAnomalies, empreinte, trouver_dossier, trouver_fichier
from .normalize import choisir_forme_canonique, cle_texte, est_vide, identifiant, normaliser_espaces, type_client

# Ordre d'insertion compatible avec les clés étrangères.
ORDRE_TABLES = [
    "clients", "chantiers", "devis", "lignes_devis", "produits_alias", "poses",
    "factures", "lignes_facture", "ecritures_compta", "anomalies",
]
REMARQUE_ETAGE = "etage sans asc"  # « 3e étage sans asc. » -> règle MAJ-CHNT-ACCES-08


# ---------------------------------------------------------------------------
# Schéma
# ---------------------------------------------------------------------------

# db/schema.sql est en syntaxe PostgreSQL ; seules adaptations pour SQLite, appliquées telles quelles.
TRADUCTIONS_SQLITE = {
    "SERIAL PRIMARY KEY": "INTEGER PRIMARY KEY",
    # Date du jour à l'heure de Paris : SQLite n'a pas de fuseaux nommés, 'localtime' prend
    # celui de la machine (Europe/Paris pour l'équipe).
    "(now() AT TIME ZONE 'Europe/Paris')::date - INTERVAL '15 days'": "date('now', 'localtime', '-15 days')",
    "((now() AT TIME ZONE 'Europe/Paris')::date - d.date_envoi)":
        "CAST(julianday(date('now', 'localtime')) - julianday(d.date_envoi) AS INTEGER)",
}


def schema_sqlite() -> str:
    """Le schéma PostgreSQL avec les seules traductions de TRADUCTIONS_SQLITE."""
    texte = SCHEMA_PATH.read_text(encoding="utf-8")
    for postgres, sqlite in TRADUCTIONS_SQLITE.items():
        if postgres not in texte:
            raise ValueError(f"schema.sql ne contient plus « {postgres} » : traduction SQLite à revoir")
        texte = texte.replace(postgres, sqlite)
    return texte


# ---------------------------------------------------------------------------
# Clients et chantiers
# ---------------------------------------------------------------------------

def construire_clients(sources: list[pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Un client par nom (casse, accents et espaces ignorés), avec l'orthographe la plus propre."""
    variantes: dict[str, list[str]] = {}
    for df in sources:
        for cle, brut in zip(df["client_cle"], df["client_source"]):
            if cle:
                variantes.setdefault(cle, []).append(brut)
    noms = {cle: choisir_forme_canonique(v) for cle, v in variantes.items()}
    ordre = sorted(noms, key=lambda c: cle_texte(noms[c]))
    ids = {cle: identifiant("CLI", i) for i, cle in enumerate(ordre, start=1)}
    clients = pd.DataFrame({
        "id": [ids[c] for c in ordre],
        "nom": [noms[c] for c in ordre],
        "nom_source": [" | ".join(sorted({normaliser_espaces(v) for v in variantes[c]})) for c in ordre],
        "type": [type_client(noms[c]) for c in ordre],
        "ville": None,  # le suivi donne la ville du chantier, pas celle du client (décision 3)
    })
    return clients, ids


def construire_chantiers(table_devis: pd.DataFrame, ids_clients: dict, noms_clients: dict,
                         journal: JournalAnomalies, fichier_devis: str) -> tuple[pd.DataFrame, dict]:
    """Un chantier = un client dans une ville (le suivi ne donne que la ville)."""
    villes: dict[str, list[str]] = {}
    for cle_ville, ville in zip(table_devis["ville_cle"], table_devis["ville"]):
        if cle_ville:
            villes.setdefault(cle_ville, []).append(ville)
    nom_ville = {cle: choisir_forme_canonique(v) for cle, v in villes.items()}
    paires = {(c, v) for c, v in zip(table_devis["client_cle"], table_devis["ville_cle"]) if c and v}
    ordre = sorted(paires, key=lambda p: (cle_texte(noms_clients[p[0]]), cle_texte(nom_ville[p[1]])))
    ids = {p: identifiant("CHA", i) for i, p in enumerate(ordre, start=1)}

    etage = {}
    for _, d in table_devis.iterrows():
        paire = (d["client_cle"], d["ville_cle"])
        if paire in ids and REMARQUE_ETAGE in (cle_texte(d["remarque"]) or "") and paire not in etage:
            etage[paire] = True
            journal.ajouter(fichier_devis, "étage sans ascenseur déduit de la remarque du devis", "corrigee",
                            ligne=d["ligne_source"], table="chantiers", id_cible=ids[paire],
                            champ="etage_sans_ascenseur", brute=d["remarque"])

    chantiers = pd.DataFrame({
        "id": [ids[p] for p in ordre],
        "client_id": [ids_clients[c] for c, _ in ordre],
        "ville": [nom_ville[v] for _, v in ordre],
        "etage_sans_ascenseur": [etage.get(p) for p in ordre],  # NULL si rien n'est dit
    })
    return chantiers, ids


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------

def _valeur_sql(valeur):
    if est_vide(valeur):
        return None
    return valeur.item() if hasattr(valeur, "item") else valeur


def ecrire_base(tables: dict[str, pd.DataFrame], chemin: Path) -> None:
    """Crée la base et insère chaque table. Les colonnes absentes du DataFrame restent NULL
    (ou prennent leur valeur par défaut) ; une colonne du DataFrame inconnue du schéma est ignorée."""
    if chemin.exists():
        chemin.unlink()
    con = sqlite3.connect(chemin)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(schema_sqlite())
        for nom in ORDRE_TABLES:
            df = tables.get(nom)
            if df is None or df.empty:
                continue
            colonnes_schema = [r[1] for r in con.execute(f"PRAGMA table_info({nom})")]
            colonnes = [c for c in colonnes_schema if c in df.columns]
            lignes = [tuple(_valeur_sql(v) for v in ligne) for ligne in df[colonnes].itertuples(index=False)]
            marques = ", ".join("?" for _ in colonnes)
            con.executemany(f"INSERT INTO {nom} ({', '.join(colonnes)}) VALUES ({marques})", lignes)
        con.commit()
        erreurs = con.execute("PRAGMA foreign_key_check").fetchall()
        if erreurs:
            raise RuntimeError(f"clés étrangères invalides : {erreurs[:5]}")
    finally:
        con.close()


def exporter_csv(chemin_db: Path, dossier: Path) -> None:
    """Un CSV par table (les anciens CSV du dossier, d'un modèle précédent, sont retirés)."""
    for ancien in dossier.glob("*.csv"):
        ancien.unlink()
    con = sqlite3.connect(chemin_db)
    try:
        for nom in ORDRE_TABLES:
            df = pd.read_sql_query(f"SELECT * FROM {nom} ORDER BY 1", con, dtype_backend="numpy_nullable")
            df.to_csv(dossier / f"{nom}.csv", index=False, encoding="utf-8", lineterminator="\n")
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def executer(raw_dir: Path = RAW_DIR, clean_dir: Path = CLEAN_DIR, manual_dir: Path = MANUAL_DIR) -> Path:
    raw_dir, clean_dir, manual_dir = Path(raw_dir).resolve(), Path(clean_dir).resolve(), Path(manual_dir).resolve()
    for lecture_seule in (raw_dir, manual_dir):
        if clean_dir == lecture_seule or lecture_seule in clean_dir.parents:
            raise ValueError(f"{clean_dir} est dans {lecture_seule} : écriture interdite")

    chemins = {cle: trouver_fichier(cle, raw_dir) for cle in FICHIERS}
    pdfs = sorted(trouver_dossier("devis_pdf", raw_dir).glob("*.pdf"), key=lambda p: p.name)
    manuels = {cle: manual_dir / nom for cle, nom in FICHIERS_MANUELS.items()}
    sources = [*chemins.values(), *pdfs, *manuels.values()]
    empreintes_avant = {p: empreinte(p) for p in sources}

    journal = JournalAnomalies()
    ref = referentiel.extraire(chemins["referentiel"], chemins["devis"], journal)
    table_devis = devis.extraire(chemins["devis"], journal)
    table_poses = poses.extraire(chemins["planning"], journal)
    ecritures = compta.extraire(chemins["compta"], journal)

    ventes = ecritures[ecritures["journal"] == "VE"]
    clients, ids_clients = construire_clients([table_devis, table_poses, ventes])
    noms_clients = dict(zip(ids_clients, clients["nom"]))
    chantiers, ids_chantiers = construire_chantiers(table_devis, ids_clients, noms_clients, journal,
                                                    chemins["devis"].name)
    table_devis["chantier_id"] = [ids_chantiers.get((c, v)) for c, v in
                                  zip(table_devis["client_cle"], table_devis["ville_cle"])]
    table_poses["client_id"] = table_poses["client_cle"].map(ids_clients)
    extraites_pdf = devis_pdf.extraire(pdfs, table_devis, ref["produits"], journal)
    table_factures, table_lignes_facture = factures.extraire(
        manuels["factures"], manuels["lignes_facture"], trouver_dossier("factures_scans", raw_dir),
        set(ecritures["piece_ref"]), journal)

    # Écritures des produits de Bruno rencontrées dans le suivi, le planning, les PDF et les factures
    # (dans l'ordre de priorité des sources).
    ecritures_produits = [(o, "suivi", l, chemins["devis"].name)
                          for l, objets in zip(table_devis["ligne_source"], table_devis["objets"]) for o in objets]
    ecritures_produits += [(o, "suivi", l, chemins["planning"].name)
                           for l, o in zip(table_poses["ligne_source"], table_poses["ouvrage"])]
    ecritures_produits += devis_pdf.ecritures_produits(extraites_pdf)
    ecritures_produits += factures.ecritures_produits(table_lignes_facture, manuels["lignes_facture"].name)
    produits_alias = graphe.construire_produits_alias(ref["produits"], ecritures_produits, journal)

    tables = {
        "clients": clients,
        "chantiers": chantiers,
        "devis": table_devis,
        "lignes_devis": devis_pdf.lignes_devis(extraites_pdf),   # SERIAL : id attribué par la base
        "produits_alias": produits_alias,
        "poses": table_poses.drop(columns=["id"]),            # SERIAL : même numérotation, dans l'ordre
        "factures": table_factures,
        "lignes_facture": table_lignes_facture,                # SERIAL : id attribué par la base
        "ecritures_compta": ecritures.drop(columns=["id"]),
        "anomalies": journal.dataframe(),
    }
    clean_dir.mkdir(parents=True, exist_ok=True)
    chemin_db = clean_dir / DB_NAME
    ecrire_base(tables, chemin_db)
    exporter_csv(chemin_db, clean_dir)
    tables_graphe = graphe.construire(ref)
    graphe.ecrire(tables_graphe, clean_dir / "graphe")
    devis_pdf.ecrire(extraites_pdf, clean_dir / "devis_pdf")

    if {p: empreinte(p) for p in sources} != empreintes_avant:
        raise RuntimeError("un fichier source (data/raw, data/manual) a été modifié pendant l'exécution")
    fichiers = {_chemin_affiche(p, raw_dir, manual_dir): empreintes_avant[p] for p in sources}
    rapport.ecrire(chemin_db, clean_dir / "rapport_qualite.md", fichiers, journal.conversions(),
                   {nom: len(t) for nom, t in tables_graphe.items()})
    return chemin_db


def _chemin_affiche(chemin: Path, raw_dir: Path, manual_dir: Path) -> str:
    """'raw/…' ou 'manual/…' pour le rapport."""
    for nom, dossier in (("raw", raw_dir), ("manual", manual_dir)):
        if dossier in chemin.parents:
            return f"{nom}/{chemin.relative_to(dossier).as_posix()}"
    return chemin.name


def main() -> None:
    chemin_db = executer()
    con = sqlite3.connect(chemin_db)
    try:
        for nom in ORDRE_TABLES:
            print(f"{nom:<18} {con.execute(f'SELECT COUNT(*) FROM {nom}').fetchone()[0]:>5}")
        a_verifier = con.execute("SELECT COUNT(*) FROM anomalies WHERE action = 'a_verifier'").fetchone()[0]
    finally:
        con.close()
    print(f"\nBase : {chemin_db}\nAnomalies a verifier : {a_verifier} (voir rapport_qualite.md)")


if __name__ == "__main__":
    main()
