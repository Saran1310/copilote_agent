"""Prépare une base de test : le pipeline de P1 est lancé une fois, dans un dossier
temporaire, pour ne jamais toucher aux fichiers de data/clean."""

import pytest

from api import config


@pytest.fixture(scope="session", autouse=True)
def base_de_test(tmp_path_factory):
    from src.ingest.run_all import executer

    dossier = tmp_path_factory.mktemp("clean")
    chemin = executer(clean_dir=dossier)
    ancien = config.DB_PATH
    config.DB_PATH = str(chemin)
    yield chemin
    config.DB_PATH = ancien
