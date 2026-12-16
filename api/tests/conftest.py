"""Prépare une base de test : le pipeline de P1 est lancé une fois, dans un dossier
temporaire, pour ne jamais toucher aux fichiers de data/clean.

L'API écrit dans la base (pré-devis, validation) : chaque test reçoit sa propre
copie de la base, pour que les tests ne dépendent pas de leur ordre."""

import shutil

import pytest

from api import config


@pytest.fixture(scope="session")
def base_de_test(tmp_path_factory):
    from src.ingest.run_all import executer

    return executer(clean_dir=tmp_path_factory.mktemp("clean"))


@pytest.fixture(autouse=True)
def base_par_test(base_de_test, tmp_path, monkeypatch):
    copie = tmp_path / "ateliers_michel.db"
    shutil.copy(base_de_test, copie)
    monkeypatch.setattr(config, "DB_PATH", str(copie))
    monkeypatch.setattr(config, "DATABASE_URL", "")  # les tests restent sur SQLite, même avec un .env
    return copie
