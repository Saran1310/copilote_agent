"""Rejoue le jeu de cas sur la vraie extraction, le vrai RAG et le vrai agent.

Ces tests sont ignorés sans clé LLM (LLM_API_KEY, dans le .env). Ils font 22 appels
au LLM, avec une pause entre deux pour rester sous la limite par minute (2 à 3 minutes en tout).
Pour les lancer : python -m unittest ia.tests.test_ia_bout_en_bout -v
"""

import importlib
import os
import time
import unittest

from ia.extraction import extraire_notes  # charge aussi le .env
from ia.tests.verifier import charger, verifier_extraction, verifier_pre_devis, verifier_reponse


def fonction(module, nom):
    try:
        return getattr(importlib.import_module(module), nom)
    except (ImportError, AttributeError):
        return None


repondre = fonction("ia.rag", "repondre")
pre_devis = fonction("ia.agent", "pre_devis")
CLE = bool(os.environ.get("LLM_API_KEY"))
PAUSE_S = 5


@unittest.skipUnless(CLE, "LLM_API_KEY non définie")
class ExtractionDesNotes(unittest.TestCase):
    def test_cas(self):
        for cas in charger("pre_devis"):
            time.sleep(PAUSE_S)
            with self.subTest(cas=cas["id"]):
                self.assertEqual(verifier_extraction(cas, extraire_notes(cas["notes"]).model_dump()), [])


@unittest.skipUnless(repondre and CLE, "ia.rag.repondre absent ou LLM_API_KEY non définie")
class QuestionsAuReferentiel(unittest.TestCase):
    def test_cas(self):
        for cas in charger("questions"):
            time.sleep(PAUSE_S)
            with self.subTest(cas=cas["id"], question=cas["question"]):
                self.assertEqual(verifier_reponse(cas, repondre(cas["question"])), [])


@unittest.skipUnless(pre_devis and CLE, "ia.agent.pre_devis absent ou LLM_API_KEY non définie")
class PreDevis(unittest.TestCase):
    def test_cas(self):
        for cas in charger("pre_devis"):
            time.sleep(PAUSE_S)
            with self.subTest(cas=cas["id"]):
                self.assertEqual(verifier_pre_devis(cas, pre_devis(cas["notes"])), [])


if __name__ == "__main__":
    unittest.main()
