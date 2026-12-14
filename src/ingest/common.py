"""Chemins, lecture des fichiers bruts et journal des anomalies."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from .normalize import cle_texte, texte_brut

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw"
CLEAN_DIR = ROOT / "data" / "clean"
MANUAL_DIR = ROOT / "data" / "manual"
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DB_NAME = "ateliers_michel.db"

FICHIERS = {
    "devis": "SUIVI DEVIS 2026 v3 FINAL (2).xlsx",
    "planning": "planning poses 2026.xlsx",
    "compta": "export_compta_2026_cabinet.csv",
    "referentiel": "2-Referentiels-Ateliers-Michel.xlsx",
}

TYPES_ANOMALIE = ("correction", "doublon", "valeur_manquante", "ambigu", "incoherence")
SOURCES = ("devis", "poses", "compta", "referentiel", "tarifs_perso")


def trouver_fichier(cle: str, raw_dir: Path = RAW_DIR) -> Path:
    """Retrouve un fichier brut par son nom, où qu'il soit sous data/raw."""
    nom = FICHIERS[cle]
    trouves = [p for p in raw_dir.rglob(nom) if "__MACOSX" not in p.parts]
    if len(trouves) != 1:
        raise FileNotFoundError(f"{nom} : {len(trouves)} fichier(s) trouvé(s) sous {raw_dir}")
    return trouves[0]


def empreinte(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lire_onglet(path: Path, onglet: str, ligne_entete: int, colonnes: dict[str, str]) -> pd.DataFrame:
    """Lit un onglet Excel en gardant les valeurs brutes (dtype object).

    ligne_entete : numéro de ligne Excel (1 = première ligne) des en-têtes.
    colonnes : en-tête attendu -> nom interne. La comparaison ignore casse et accents.
    Ajoute la colonne ligne_source (numéro de ligne Excel).
    """
    df = pd.read_excel(path, sheet_name=onglet, header=ligne_entete - 1, dtype=object, engine="openpyxl")
    attendues = {cle_texte(k): v for k, v in colonnes.items()}
    renommage = {c: attendues[cle_texte(c)] for c in df.columns if cle_texte(c) in attendues}
    manquantes = set(attendues.values()) - set(renommage.values())
    if manquantes:
        raise ValueError(f"{path.name} / {onglet} : colonnes absentes {sorted(manquantes)}")
    df = df.rename(columns=renommage)[list(attendues.values())]
    df.insert(0, "ligne_source", df.index + ligne_entete + 1)
    return df


class JournalAnomalies:
    """Collecte les corrections, doublons et cas ambigus de toutes les sources."""

    def __init__(self) -> None:
        self._lignes: list[dict] = []

    def ajouter(
        self,
        source: str,
        type_anomalie: str,
        description: str,
        *,
        ligne: int | None = None,
        champ: str | None = None,
        brute=None,
        retenue=None,
        a_trancher: bool = False,
    ) -> None:
        if source not in SOURCES:
            raise ValueError(f"source inconnue : {source}")
        if type_anomalie not in TYPES_ANOMALIE:
            raise ValueError(f"type d'anomalie inconnu : {type_anomalie}")
        self._lignes.append(
            {
                "source": source,
                "ligne_source": None if ligne is None else int(ligne),
                "champ": champ,
                "valeur_brute": texte_brut(brute),
                "valeur_retenue": texte_brut(retenue),
                "type_anomalie": type_anomalie,
                "description": description,
                "a_trancher": bool(a_trancher),
            }
        )

    def __len__(self) -> int:
        return len(self._lignes)

    def dataframe(self) -> pd.DataFrame:
        colonnes = ["source", "ligne_source", "champ", "valeur_brute", "valeur_retenue",
                    "type_anomalie", "description", "a_trancher"]
        df = pd.DataFrame(self._lignes, columns=colonnes)
        df.insert(0, "anomalie_id", range(1, len(df) + 1))
        return df
