"""Rejoue le jeu de cas sur le vrai RAG et le vrai agent.

Ces tests sont ignorés tant que ia/rag.py et ia/agent.py n'existent pas, ou sans clé LLM
(variable LLM_API_KEY). Pour les lancer : python -m unittest ia.tests.test_ia_bout_en_bout -v
"""

import importlib
import os
import unittest

from ia.tests.verifier import charger, verifier_pre_devis, verifier_reponse


def fonction(module, nom):
    try:
        return getattr(importlib.import_module(module), nom)
    except (ImportError, AttributeError):
        return None


repondre = fonction("ia.rag", "repondre")
pre_devis = fonction("ia.agent", "pre_devis")
CLE = bool(os.environ.get("LLM_API_KEY"))


@unittest.skipUnless(repondre and CLE, "ia.rag.repondre absent ou LLM_API_KEY non définie")
class QuestionsAuReferentiel(unittest.TestCase):
    def test_cas(self):
        for cas in charger("questions"):
            with self.subTest(cas=cas["id"], question=cas["question"]):
                self.assertEqual(verifier_reponse(cas, repondre(cas["question"])), [])


@unittest.skipUnless(pre_devis and CLE, "ia.agent.pre_devis absent ou LLM_API_KEY non définie")
class PreDevis(unittest.TestCase):
    def test_cas(self):
        for cas in charger("pre_devis"):
            with self.subTest(cas=cas["id"]):
                self.assertEqual(verifier_pre_devis(cas, pre_devis(cas["notes"])), [])


if __name__ == "__main__":
    unittest.main()
