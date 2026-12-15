"""Vérifie le jeu de cas lui-même, et l'outil qui compare une sortie à un cas.

Ces tests ne demandent ni LLM ni graphe : ils tournent partout.
"""

import unittest

from ia.tests.verifier import charger, verifier_pre_devis, verifier_reponse

# Identifiants du référentiel (2-Referentiels-Ateliers-Michel.xlsx), accords nommés selon le contrat §1.
REGLES = {"RGE-FEN-01", "RGE-BAIE-02", "RGE-PORTE-03", "RGE-VOLET-04", "TVA-RENO-STD-05",
          "TVA-NEUF-AGENC-06", "MAJ-CHNT-DEPOSE-07", "MAJ-CHNT-ACCES-08", "MAJ-CHNT-CENTRE-09"}
PRODUITS = {"KL-FEN-ALU-01", "KL-BAIE-ALU-02", "KL-PORTE-ALU-03", "PVC-FEN-CONF-04",
            "PVC-PORTE-FEN-05", "BOIS-FEN-CHENE-06", "BOIS-PORTE-MASSIF-07", "VR-SOLAIRE-BUB-08",
            "VR-ELEC-SOMFY-09", "AGENC-DRESSING-10", "AGENC-BIBLIO-12", "BOIS-FEN-MELEZE-13",
            "KL-BAIE-GALAND-14", "PVC-OSCILLO-015"}
ACCORDS = {"ACC-KLINE", "ACC-DECEUNINCK", "ACC-BUBENDORFF", "ACC-SOMFYBUBENDORFF",
           "ACC-MILLETPORTESFENETRES"}
TAUX_TVA = {5.5, 10, 20}


class JeuDeQuestions(unittest.TestCase):
    def test_identifiants_uniques(self):
        ids = [c["id"] for c in charger("questions")]
        self.assertEqual(len(ids), len(set(ids)))

    def test_sources_connues(self):
        connues = REGLES | PRODUITS | ACCORDS
        for cas in charger("questions"):
            with self.subTest(cas=cas["id"]):
                self.assertLessEqual(set(cas["sources_attendues"]) | set(cas["sources_interdites"]), connues)

    def test_non_trouve_sans_source(self):
        for cas in charger("questions"):
            if not cas["trouve"]:
                with self.subTest(cas=cas["id"]):
                    self.assertEqual(cas["sources_attendues"], [])

    def test_au_moins_deux_questions_hors_referentiel(self):
        self.assertGreaterEqual(sum(not c["trouve"] for c in charger("questions")), 2)


class JeuDeNotes(unittest.TestCase):
    def test_references_connues(self):
        for cas in charger("pre_devis"):
            with self.subTest(cas=cas["id"]):
                refs = {l["produit_ref"] for l in cas["lignes_attendues"]} | set(cas["produits_interdits"])
                self.assertLessEqual(refs, PRODUITS)
                self.assertLessEqual(set(cas["regles_attendues"]) | set(cas["regles_interdites"]), REGLES)
                for ligne in cas["lignes_attendues"]:
                    self.assertIn(ligne["taux_tva"], TAUX_TVA)

    def test_les_quatre_notes(self):
        fichiers = sorted(c["fichier"] for c in charger("pre_devis"))
        self.assertEqual(fichiers, ["note_01.txt", "note_02.txt", "note_03.txt", "note_04.txt"])


class OutilDeComparaison(unittest.TestCase):
    """L'outil doit accepter une bonne sortie et repérer chaque erreur."""

    def setUp(self):
        self.q01 = next(c for c in charger("questions") if c["id"] == "Q01")
        self.q11 = next(c for c in charger("questions") if c["id"] == "Q11")
        self.n04 = next(c for c in charger("pre_devis") if c["id"] == "N04-Rouxel")

    def bonne_reponse_q01(self):
        return {"reponse": "TVA à 5,5 % : Uw 1,40 <= 1,40, logement de 1978.",
                "sources": [{"type": "regle", "id": "RGE-BAIE-02", "libelle": "", "extrait": ""}],
                "trouve": True}

    def test_reponse_juste(self):
        self.assertEqual(verifier_reponse(self.q01, self.bonne_reponse_q01()), [])

    def test_mauvaise_regle_reperee(self):
        sortie = self.bonne_reponse_q01()
        sortie["sources"] = [{"type": "regle", "id": "RGE-FEN-01"}]
        ecarts = verifier_reponse(self.q01, sortie)
        self.assertIn("source RGE-BAIE-02 non citée", ecarts)
        self.assertIn("source RGE-FEN-01 citée à tort", ecarts)

    def test_reponse_sans_source_reperee(self):
        sortie = self.bonne_reponse_q01()
        sortie["sources"] = []
        self.assertIn("réponse trouvée sans aucune source", verifier_reponse(self.q01, sortie))

    def test_hors_referentiel(self):
        sortie = {"reponse": "Je n'ai pas trouvé cette information dans le référentiel.",
                  "sources": [], "trouve": False}
        self.assertEqual(verifier_reponse(self.q11, sortie), [])

    def bon_pre_devis_n04(self):
        return {
            "lignes": [
                {"type_ligne": "produit", "produit_ref": "KL-PORTE-ALU-03", "quantite": "1", "taux_tva": "5.5"},
                {"type_ligne": "pose", "produit_ref": None, "quantite": "4", "taux_tva": "5.5"},
            ],
            "regles_appliquees": [{"id": "RGE-PORTE-03"}],
            "points_a_verifier": ["Volets battants bois : absents du référentiel, non chiffrés.",
                                  "Année de construction inconnue : logement de plus de 2 ans supposé."],
            "totaux": {"total_ht": "2250.00", "total_tva": "123.75", "total_ttc": "2373.75"},
            "duree_ms": 12000,
        }

    def test_pre_devis_juste(self):
        self.assertEqual(verifier_pre_devis(self.n04, self.bon_pre_devis_n04()), [])

    def test_volet_invente_repere(self):
        sortie = self.bon_pre_devis_n04()
        sortie["lignes"].append({"type_ligne": "produit", "produit_ref": "VR-ELEC-SOMFY-09",
                                 "quantite": "2", "taux_tva": "5.5"})
        self.assertIn("produit VR-ELEC-SOMFY-09 chiffré à tort", verifier_pre_devis(self.n04, sortie))

    def test_mauvaise_tva_reperee(self):
        sortie = self.bon_pre_devis_n04()
        sortie["lignes"][0]["taux_tva"] = "10"
        self.assertEqual(verifier_pre_devis(self.n04, sortie), ["KL-PORTE-ALU-03 : TVA [Decimal('10')], attendu 5.5"])

    def test_delai_depasse(self):
        sortie = self.bon_pre_devis_n04()
        sortie["duree_ms"] = 75_000
        self.assertEqual(len(verifier_pre_devis(self.n04, sortie)), 1)


if __name__ == "__main__":
    unittest.main()
