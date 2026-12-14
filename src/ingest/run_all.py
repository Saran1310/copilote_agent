"""Pipeline complet : sources brutes -> data/clean/ateliers_michel.db + CSV + rapport.

Usage (depuis la racine du dépôt) : python -m src.ingest.run_all

Étapes :
  1. lecture et normalisation de chaque source (référentiel, devis, poses, compta) ;
  2. construction des clients et chantiers communs aux sources ;
  3. rattachement des ouvrages aux produits et des fournisseurs via le fichier d'alias ;
  4. écriture de la base (db/schema.sql), des CSV propres et de rapport_qualite.md ;
  5. vérification que les fichiers de data/raw n'ont pas changé.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from . import compta, devis, poses, rapport, referentiel
from .common import (
    CLEAN_DIR,
    DB_NAME,
    FICHIERS,
    MANUAL_DIR,
    RAW_DIR,
    SCHEMA_PATH,
    JournalAnomalies,
    empreinte,
    trouver_fichier,
)
from .normalize import choisir_forme_canonique, cle_texte, est_vide, normaliser_espaces, type_client

# Ordre d'insertion compatible avec les clés étrangères.
ORDRE_TABLES = [
    "fournisseurs", "fournisseur_alias", "produits", "regles", "accords", "clients", "chantiers",
    "devis", "devis_ouvrages", "poseurs", "poses", "pose_poseurs", "ecritures_compta", "anomalies",
]


# ---------------------------------------------------------------------------
# Entités communes
# ---------------------------------------------------------------------------

def construire_clients(sources: dict[str, pd.DataFrame], log: JournalAnomalies) -> tuple[pd.DataFrame, dict]:
    """Un client par clé (casse et accents ignorés), avec l'orthographe la plus propre."""
    variantes: dict[str, list[str]] = {}
    for df in sources.values():
        for cle, brut in zip(df["client_cle"], df["client_source"]):
            if cle:
                variantes.setdefault(cle, []).append(brut)
    noms = {cle: choisir_forme_canonique(v) for cle, v in variantes.items()}
    ordre = sorted(noms, key=lambda c: cle_texte(noms[c]))
    clients = pd.DataFrame({
        "client_id": range(1, len(ordre) + 1),
        "nom": [noms[c] for c in ordre],
        "type_client": [type_client(noms[c]) for c in ordre],
    })
    ids = {cle: i for i, cle in enumerate(ordre, start=1)}

    for source, df in sources.items():
        for ligne, cle, brut in zip(df["ligne_source"], df["client_cle"], df["client_source"]):
            if cle and normaliser_espaces(brut) != noms[cle]:
                log.ajouter(source, "correction", "Nom de client normalisé", ligne=ligne, champ="client",
                            brute=brut, retenue=noms[cle])
    return clients, ids


def construire_chantiers(sources: list[pd.DataFrame], ids_clients: dict) -> tuple[pd.DataFrame, dict]:
    """Un chantier = un client dans une ville (aucune adresse dans les sources)."""
    villes: dict[str, list[str]] = {}
    paires = set()
    for df in sources:
        for cle_client, cle_ville, ville in zip(df["client_cle"], df["ville_cle"], df["ville"]):
            if cle_client and cle_ville:
                villes.setdefault(cle_ville, []).append(ville)
                paires.add((cle_client, cle_ville))
    nom_ville = {cle: choisir_forme_canonique(v) for cle, v in villes.items()}
    ordre = sorted(paires, key=lambda p: (ids_clients[p[0]], p[1]))
    chantiers = pd.DataFrame({
        "chantier_id": range(1, len(ordre) + 1),
        "client_id": [ids_clients[c] for c, _ in ordre],
        "ville": [nom_ville[v] for _, v in ordre],
    })
    return chantiers, {p: i for i, p in enumerate(ordre, start=1)}


def index_produits(produits: pd.DataFrame) -> dict[str, int | None]:
    """Désignation -> produit_id ; None si deux produits ont la même désignation."""
    index: dict[str, int | None] = {}
    for designation, produit_id in zip(produits["designation"], produits["produit_id"]):
        cle = cle_texte(designation)
        index[cle] = None if cle in index else int(produit_id)
    return index


def rattacher_produits(df: pd.DataFrame, colonne: str, index: dict, source: str, log: JournalAnomalies) -> pd.Series:
    resultat = []
    for ligne, ouvrage in zip(df["ligne_source"], df[colonne]):
        cle = cle_texte(ouvrage)
        produit_id = index.get(cle)
        if cle and produit_id is None:
            description = ("Ouvrage correspondant à plusieurs produits" if cle in index
                           else "Ouvrage sans produit correspondant")
            log.ajouter(source, "ambigu", description, ligne=ligne, champ="ouvrage", brute=ouvrage, a_trancher=True)
        resultat.append(produit_id)
    return pd.Series(resultat, index=df.index, dtype="Int64")


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------

def _valeur_sql(valeur):
    if est_vide(valeur):
        return None
    return valeur.item() if hasattr(valeur, "item") else valeur


def ecrire_base(tables: dict[str, pd.DataFrame], chemin: Path) -> None:
    if chemin.exists():
        chemin.unlink()
    con = sqlite3.connect(chemin)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        for nom in ORDRE_TABLES:
            colonnes = [r[1] for r in con.execute(f"PRAGMA table_info({nom})")]
            df = tables[nom]
            manquantes = set(colonnes) - set(df.columns)
            if manquantes:
                raise ValueError(f"table {nom} : colonnes non produites {sorted(manquantes)}")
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
    raw_dir, clean_dir, manual_dir = (Path(p).resolve() for p in (raw_dir, clean_dir, manual_dir))
    for sortie in (clean_dir, manual_dir):
        if sortie == raw_dir or raw_dir in sortie.parents:
            raise ValueError(f"{sortie} est dans data/raw : écriture interdite")

    chemins = {cle: trouver_fichier(cle, raw_dir) for cle in FICHIERS}
    empreintes_avant = {cle: empreinte(p) for cle, p in chemins.items()}

    log = JournalAnomalies()
    ref = referentiel.extraire(chemins["referentiel"], chemins["devis"], log)
    table_devis, ouvrages = devis.extraire(chemins["devis"], log)
    table_poses, equipes = poses.extraire(chemins["planning"], log)
    ecritures = compta.extraire(chemins["compta"], log)

    # Clients et chantiers communs
    ventes = ecritures[ecritures["journal"] == "VE"]
    clients, ids_clients = construire_clients({"devis": table_devis, "poses": table_poses, "compta": ventes}, log)
    chantiers, ids_chantiers = construire_chantiers([table_devis, table_poses], ids_clients)
    for df in (table_devis, table_poses):
        df["client_id"] = df["client_cle"].map(ids_clients).astype("Int64")
        df["chantier_id"] = pd.Series([ids_chantiers.get((c, v)) for c, v in zip(df["client_cle"], df["ville_cle"])],
                                      index=df.index, dtype="Int64")
    ecritures["client_id"] = ecritures["client_cle"].map(ids_clients).astype("Int64")

    chantiers_devis = set(table_devis["chantier_id"].dropna())
    for ligne, chantier in zip(table_poses["ligne_source"], table_poses["chantier_id"]):
        if not pd.isna(chantier) and chantier not in chantiers_devis:
            log.ajouter("poses", "ambigu", "Pose sans devis pour ce client dans cette ville", ligne=ligne,
                        champ="client/adresse", retenue=f"chantier {chantier}")

    # Produits
    produits = ref["produits"]
    index = index_produits(produits)
    ouvrages["produit_id"] = rattacher_produits(ouvrages, "ouvrage_source", index, "devis", log)
    table_poses["produit_id"] = rattacher_produits(table_poses, "ouvrage_source", index, "poses", log)

    # Fournisseurs et alias (rattachement manuel uniquement)
    fournisseurs = ref["fournisseurs"]
    alias_vus: dict[str, set[str]] = {}
    for alias in ecritures["fournisseur_alias"].dropna():
        alias_vus.setdefault(alias, set()).add("compta")
    for alias in produits.loc[produits["origine"] == "tarifs_perso", "fournisseur_source"].dropna():
        alias_vus.setdefault(alias, set()).add("tarifs_perso")
    alias_csv = referentiel.lire_ou_creer_alias(alias_vus, manual_dir / referentiel.FICHIER_ALIAS)
    table_alias = referentiel.resoudre_alias(alias_csv, alias_vus, fournisseurs, log)

    id_par_nom = dict(zip(fournisseurs["nom"], fournisseurs["fournisseur_id"]))
    id_par_alias = dict(zip(table_alias["alias"], table_alias["fournisseur_id"]))
    produits["fournisseur_id"] = pd.Series(
        [id_par_nom.get(nom) if origine == "referentiel" else id_par_alias.get(alias)
         for origine, nom, alias in zip(produits["origine"], produits["fournisseur_nom"], produits["fournisseur_source"])],
        index=produits.index, dtype="Int64")
    accords = ref["accords"]
    accords["fournisseur_id"] = accords["fournisseur_nom"].map(id_par_nom).astype("Int64")

    # Poseurs
    noms_poseurs = sorted(equipes["poseur"].unique(), key=cle_texte)
    poseurs = pd.DataFrame({"poseur_id": range(1, len(noms_poseurs) + 1), "nom": noms_poseurs})
    pose_poseurs = (equipes
                    .merge(table_poses[["ligne_source", "pose_id"]], on="ligne_source")
                    .merge(poseurs, left_on="poseur", right_on="nom")[["pose_id", "poseur_id"]]
                    .sort_values(["pose_id", "poseur_id"]))

    tables = {
        "fournisseurs": fournisseurs,
        "fournisseur_alias": table_alias,
        "produits": produits,
        "regles": ref["regles"],
        "accords": accords,
        "clients": clients,
        "chantiers": chantiers,
        "devis": table_devis,
        "devis_ouvrages": ouvrages,
        "poseurs": poseurs,
        "poses": table_poses,
        "pose_poseurs": pose_poseurs,
        "ecritures_compta": ecritures,
        "anomalies": log.dataframe(),
    }

    clean_dir.mkdir(parents=True, exist_ok=True)
    chemin_db = clean_dir / DB_NAME
    ecrire_base(tables, chemin_db)
    exporter_csv(chemin_db, clean_dir)

    empreintes_apres = {cle: empreinte(p) for cle, p in chemins.items()}
    if empreintes_apres != empreintes_avant:
        raise RuntimeError("un fichier de data/raw a été modifié pendant l'exécution")
    fichiers = {chemins[c].relative_to(raw_dir).as_posix(): empreintes_avant[c] for c in FICHIERS}
    rapport.ecrire(chemin_db, clean_dir / "rapport_qualite.md", fichiers)
    return chemin_db


def main() -> None:
    chemin_db = executer()
    con = sqlite3.connect(chemin_db)
    try:
        for nom in ORDRE_TABLES:
            print(f"{nom:<18} {con.execute(f'SELECT COUNT(*) FROM {nom}').fetchone()[0]:>5}")
        a_trancher = con.execute("SELECT COUNT(*) FROM anomalies WHERE a_trancher").fetchone()[0]
    finally:
        con.close()
    print(f"\nBase : {chemin_db}\nCas a trancher : {a_trancher} (voir rapport_qualite.md)")


if __name__ == "__main__":
    main()
