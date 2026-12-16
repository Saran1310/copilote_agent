"""Copie la base SQLite du pipeline dans PostgreSQL (Supabase), une seule fois.

    python -m src.ingest.run_all          # 1. produit data/clean/ateliers_michel.db
    python -m src.ingest.vers_postgres    # 2. crée les tables dans DATABASE_URL et les remplit

DATABASE_URL est lue dans l'environnement ou dans .env (jamais dans Git).
Ce script n'est PAS lancé à chaque déploiement : la base en ligne garde les
pré-devis enregistrés par l'API. Si les tables existent déjà, il s'arrête ;
`--remplacer` les supprime et repart des données du pipeline (pré-devis perdus).

Sécurité : la sécurité au niveau des lignes (RLS) est activée sur chaque table,
sans aucune règle d'accès. L'API, connectée avec le compte propriétaire, lit et
écrit normalement ; l'API publique de Supabase (clé anon) ne voit rien.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv

from .common import CLEAN_DIR, DB_NAME, SCHEMA_PATH
from .run_all import ORDRE_TABLES

VUES = ["v_tableau_de_bord", "v_devis_sans_reponse"]


def creer_tables(con, remplacer: bool) -> None:
    from api.donnees import TABLE_DEVIS_IA

    existe = con.execute("SELECT to_regclass('public.devis') IS NOT NULL").fetchone()[0]
    if existe and not remplacer:
        sys.exit("Les tables existent déjà dans DATABASE_URL : rien n'est modifié.\n"
                 "Pour tout effacer (pré-devis compris) et recharger : ajouter --remplacer.")
    for vue in VUES:
        con.execute(f"DROP VIEW IF EXISTS {vue}")
    for table in ["devis_ia", *reversed(ORDRE_TABLES)]:
        con.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    con.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
    con.execute(TABLE_DEVIS_IA)
    for table in ["devis_ia", *ORDRE_TABLES]:
        con.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    for vue in VUES:  # une vue lit les tables avec les droits de celui qui l'interroge
        con.execute(f"ALTER VIEW {vue} SET (security_invoker = on)")


def types_colonnes(con, table: str) -> dict[str, str]:
    return dict(con.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s", (table,)
    ).fetchall())


def copier(source: sqlite3.Connection, con, table: str) -> int:
    types = types_colonnes(con, table)
    curseur = source.execute(f"SELECT * FROM {table} ORDER BY 1")
    colonnes = [c[0] for c in curseur.description]
    booleens = [i for i, c in enumerate(colonnes) if types[c] == "boolean"]  # SQLite : 0 / 1
    lignes = []
    for ligne in curseur:
        ligne = list(ligne)
        for i in booleens:
            ligne[i] = None if ligne[i] is None else bool(ligne[i])
        lignes.append(ligne)
    if lignes:
        marques = ", ".join(["%s"] * len(colonnes))
        with con.cursor() as c:
            c.executemany(f"INSERT INTO {table} ({', '.join(colonnes)}) VALUES ({marques})", lignes)
    if "id" in types and types["id"] == "integer":  # SERIAL : la suite reprend après le plus grand id
        con.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table}")
    return len(lignes)


def main() -> None:
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remplacer", action="store_true", help="supprimer les tables existantes et recharger")
    parser.add_argument("--sqlite", type=Path, default=CLEAN_DIR / DB_NAME, help="base SQLite à copier")
    args = parser.parse_args()

    load_dotenv()
    url = os.getenv("DATABASE_URL", "")
    if not url:
        sys.exit("DATABASE_URL est vide : la mettre dans .env (adresse « Session pooler » de Supabase).")
    if not args.sqlite.exists():
        sys.exit(f"{args.sqlite} n'existe pas : lancer d'abord `python -m src.ingest.run_all`.")

    source = sqlite3.connect(args.sqlite)
    with psycopg.connect(url, prepare_threshold=None) as con:  # une transaction : tout ou rien
        creer_tables(con, args.remplacer)
        for table in ORDRE_TABLES:
            print(f"{table:<18} {copier(source, con, table):>5} lignes")
    source.close()
    print("Base PostgreSQL prête.")


if __name__ == "__main__":
    main()