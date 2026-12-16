"""Chemins, lecture des fichiers bruts et journal des anomalies."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from .normalize import cle_texte, texte_brut

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw"
MANUAL_DIR = ROOT / "data" / "manual"   # saisies à la main (factures), lues seulement
CLEAN_DIR = ROOT / "data" / "clean"
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DB_NAME = "ateliers_michel.db"

FICHIERS = {
    "devis": "SUIVI DEVIS 2026 v3 FINAL (2).xlsx",
    "planning": "planning poses 2026.xlsx",
    "compta": "export_compta_2026_cabinet.csv",
    "referentiel": "2-Referentiels-Ateliers-Michel.xlsx",
}

FICHIERS_MANUELS = {
    "factures": "factures_saisies.csv",
    "lignes_facture": "lignes_facture_saisies.csv",
}

DOSSIERS = {
    "devis_pdf": "04-Devis-anciens",
    "factures_scans": "03-Factures-fournisseurs-scannees",
}

ACTIONS = ("ignoree", "corrigee", "a_verifier")


def trouver_fichier(cle: str, raw_dir: Path = RAW_DIR) -> Path:
    """Retrouve un fichier brut par son nom, où qu'il soit sous data/raw."""
    nom = FICHIERS[cle]
    trouves = [p for p in raw_dir.rglob(nom) if "__MACOSX" not in p.parts]
    if len(trouves) != 1:
        raise FileNotFoundError(f"{nom} : {len(trouves)} fichier(s) trouvé(s) sous {raw_dir}")
    return trouves[0]


def trouver_dossier(cle: str, raw_dir: Path = RAW_DIR) -> Path:
    """Le dossier DOSSIERS[cle] sous raw_dir (un seul attendu, hors __MACOSX)."""
    nom = DOSSIERS[cle]
    trouves = [p for p in raw_dir.rglob(nom) if p.is_dir() and "__MACOSX" not in p.parts]
    if len(trouves) != 1:
        raise FileNotFoundError(f"{nom} : {len(trouves)} dossier(s) trouvé(s) sous {raw_dir}")
    return trouves[0]


def empreinte(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lire_onglet(path: Path, onglet: str, ligne_entete: int, colonnes: dict[str, str]) -> pd.DataFrame:
    """Lit un onglet Excel en gardant les valeurs brutes (dtype object).

    ligne_entete : numéro de ligne Excel (1 = première ligne) des en-têtes.
    colonnes : en-tête attendu -> nom interne. La comparaison ignore casse et accents.
    Ajoute la colonne ligne_source (numéro de ligne Excel).
    """
    # keep_default_na=False : « N/A », « NA », « null » restent du texte (pandas les viderait sinon).
    df = pd.read_excel(path, sheet_name=onglet, header=ligne_entete - 1, dtype=object, engine="openpyxl",
                       keep_default_na=False, na_values=[""])
    attendues = {cle_texte(k): v for k, v in colonnes.items()}
    renommage = {c: attendues[cle_texte(c)] for c in df.columns if cle_texte(c) in attendues}
    manquantes = set(attendues.values()) - set(renommage.values())
    if manquantes:
        raise ValueError(f"{path.name} / {onglet} : colonnes absentes {sorted(manquantes)}")
    df = df.rename(columns=renommage)[list(attendues.values())]
    df.insert(0, "ligne_source", df.index + ligne_entete + 1)
    return df


class JournalAnomalies:
    """Collecte les anomalies au format du contrat (section 2, table anomalies).

    Une anomalie = une valeur qu'on n'a pas pu nettoyer (action a_verifier), qu'on a
    corrigée par hypothèse (corrigee) ou une ligne écartée (ignoree).

    Les simples conversions de format (« 8 330€ » -> 8330) ne sont pas des anomalies :
    elles sont seulement comptées (méthode compter), avec quelques exemples, pour le rapport.
    """

    COLONNES = ["fichier_source", "ligne_source", "table_cible", "id_cible", "champ",
                "valeur_brute", "probleme", "action"]

    def __init__(self) -> None:
        self._lignes: list[dict] = []
        self._conversions: dict[tuple[str, str, str], dict] = {}

    def ajouter(self, fichier: str, probleme: str, action: str, *, ligne: int | None = None,
                table: str | None = None, id_cible=None, champ: str | None = None, brute=None) -> None:
        if action not in ACTIONS:
            raise ValueError(f"action inconnue : {action}")
        self._lignes.append({
            "fichier_source": fichier,
            "ligne_source": None if ligne is None else int(ligne),
            "table_cible": table,
            "id_cible": texte_brut(id_cible),
            "champ": champ,
            "valeur_brute": texte_brut(brute),
            "probleme": probleme,
            "action": action,
        })

    def compter(self, fichier: str, champ: str, conversion: str, brute=None, retenue=None) -> None:
        entree = self._conversions.setdefault((fichier, champ, conversion), {"nb": 0, "exemples": []})
        entree["nb"] += 1
        exemple = (texte_brut(brute), texte_brut(retenue))
        if exemple not in entree["exemples"] and len(entree["exemples"]) < 3:
            entree["exemples"].append(exemple)

    def __len__(self) -> int:
        return len(self._lignes)

    def dataframe(self) -> pd.DataFrame:
        return pd.DataFrame(self._lignes, columns=self.COLONNES)

    def conversions(self) -> pd.DataFrame:
        lignes = [{"fichier_source": f, "champ": c, "conversion": conv, "nb": v["nb"],
                   "exemples": " ; ".join(f"`{b}` → `{r}`" for b, r in v["exemples"])}
                  for (f, c, conv), v in sorted(self._conversions.items())]
        return pd.DataFrame(lignes, columns=["fichier_source", "champ", "conversion", "nb", "exemples"])


class NotesLigne:
    """Anomalies et conversions d'une ligne, en attente : on ne les reporte dans le
    journal que si la ligne est gardée (une ligne DOUBLON supprimée n'a qu'une anomalie)."""

    def __init__(self) -> None:
        self._appels: list[tuple[str, tuple, dict]] = []

    def ajouter(self, *args, **kwargs) -> None:
        self._appels.append(("ajouter", args, kwargs))

    def compter(self, *args, **kwargs) -> None:
        self._appels.append(("compter", args, kwargs))

    def reporter(self, journal: JournalAnomalies, **valeurs_par_defaut) -> None:
        for methode, args, kwargs in self._appels:
            if methode == "ajouter":
                kwargs = {**valeurs_par_defaut, **kwargs}
            getattr(journal, methode)(*args, **kwargs)
