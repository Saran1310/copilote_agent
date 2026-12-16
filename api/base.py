"""Connexion à la base : PostgreSQL (Supabase) si DATABASE_URL est remplie, sinon SQLite.

- En ligne (Render) : DATABASE_URL = adresse « Session pooler » de Supabase. Les
  pré-devis y restent, même quand Render redémarre ou redéploie.
- En local et dans les tests : DATABASE_URL vide, base SQLite produite par
  `python -m src.ingest.run_all` (comme avant).

Le reste de l'API écrit ses requêtes une seule fois, avec des `?` comme SQLite :
pour PostgreSQL, ils sont changés en `%s`. Les lignes lues se comportent pareil
dans les deux cas : ligne["colonne"], ligne[0], et les dates en texte AAAA-MM-JJ.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

from api import config
from api.erreurs import ErreurAPI

RACINE = Path(__file__).resolve().parents[1]

try:
    import psycopg
    ERREURS_BASE: tuple = (sqlite3.Error, psycopg.Error)
except ImportError:  # psycopg n'est utile qu'avec DATABASE_URL
    psycopg = None
    ERREURS_BASE = (sqlite3.Error,)


def postgres() -> bool:
    return bool(config.DATABASE_URL)


def chemin_sqlite() -> Path:
    return Path(config.DB_PATH) if config.DB_PATH else RACINE / "data" / "clean" / "ateliers_michel.db"


class Ligne(tuple):
    """Une ligne PostgreSQL lisible comme un sqlite3.Row : par nom ou par position."""

    def __new__(cls, noms, valeurs):
        ligne = super().__new__(cls, (v.isoformat() if isinstance(v, (date, datetime)) else v for v in valeurs))
        ligne.noms = {n: i for i, n in enumerate(noms)}
        return ligne

    def __getitem__(self, cle):
        if isinstance(cle, str):
            return super().__getitem__(self.noms[cle])
        return super().__getitem__(cle)

    def keys(self):
        return list(self.noms)


def fabrique_lignes(curseur):
    noms = [c.name for c in curseur.description] if curseur.description else []
    return lambda valeurs: Ligne(noms, valeurs)


class ConnexionPostgres:
    """Même usage qu'une connexion sqlite3 : `with ... as con:` puis `con.execute(sql, params)`.
    Le bloc `with` est une transaction : tout est validé à la fin, ou tout est annulé."""

    def __init__(self, con):
        self.con = con

    def execute(self, sql: str, params=()):
        return self.con.execute(sql.replace("?", "%s"), params)

    def __enter__(self):
        return self

    def __exit__(self, type_erreur, *_):
        try:
            if type_erreur is None:
                self.con.commit()
            else:
                self.con.rollback()
        finally:
            self.con.close()


def ouvrir(ecriture: bool = False):
    """Connexion à la base ; 503 BASE_INDISPONIBLE si elle n'est pas joignable."""
    if postgres():
        if psycopg is None:
            raise ErreurAPI(503, "BASE_INDISPONIBLE", "psycopg n'est pas installé (api/requirements.txt).")
        try:
            # prepare_threshold=None : compatible avec les deux poolers de Supabase.
            con = psycopg.connect(config.DATABASE_URL, row_factory=fabrique_lignes,
                                  prepare_threshold=None, connect_timeout=10)
        except psycopg.Error as e:
            raise ErreurAPI(503, "BASE_INDISPONIBLE", "La base PostgreSQL ne répond pas.") from e
        return ConnexionPostgres(con)

    chemin = chemin_sqlite()
    if not chemin.exists():
        raise ErreurAPI(503, "BASE_INDISPONIBLE",
                        "La base n'est pas générée : lancer `python -m src.ingest.run_all`.")
    if ecriture:
        con = sqlite3.connect(chemin)
    else:
        con = sqlite3.connect(f"file:{chemin.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def table_existe(con, nom: str) -> bool:
    if postgres():
        return con.execute("SELECT to_regclass(?) IS NOT NULL", (nom,)).fetchone()[0]
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (nom,)).fetchone() is not None


def verrou_numerotation(con) -> None:
    """Deux pré-devis enregistrés en même temps ne doivent pas prendre le même numéro :
    sous PostgreSQL, ils passent l'un après l'autre jusqu'à la fin de leur transaction.
    (SQLite n'accepte de toute façon qu'une écriture à la fois.)"""
    if postgres():
        con.execute("SELECT pg_advisory_xact_lock(2026)")