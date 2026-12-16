"""Les 5 outils et les garde-fous du RAG, sans réseau ni clé."""

import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

from ia import outils, rag
from ia.tests.verifier import charger

JOUR = date(2026, 12, 16)


class Outils(unittest.TestCase):
    def test_prix_et_accord(self):
        p = outils.prix_et_accord("KL-BAIE-ALU-02", JOUR)
        self.assertEqual((p["prix_vente_ht"], p["temps_pose_h"], p["fournisseur"]),
                         (Decimal("1470"), Decimal("4.5"), "K-Line"))
        self.assertEqual((p["accord_id"], p["accord_actif"], p["remise_pct"]), ("ACC-KLINE", True, 8))
        self.assertFalse(outils.prix_et_accord("KL-BAIE-ALU-02", date(2027, 1, 1))["accord_actif"])

    def test_tva_et_mention_recopiee(self):
        tva = outils.tva_applicable("PVC-FEN-CONF-04", annee_construction=1978)
        self.assertEqual((tva["taux"], tva["regle"]), (Decimal("5.5"), "RGE-FEN-01"))
        regle = next(l for l in (outils.RACINE / "data/clean/graphe/regles.csv").read_text("utf-8").splitlines()
                     if l.startswith("RGE-FEN-01"))
        self.assertIn(tva["mention_obligatoire"], regle)
        self.assertEqual(outils.tva_applicable("PVC-FEN-CONF-04", local_professionnel=True)["taux"], 20)

    def test_majorations(self):
        pct = {m["regle"]: m["pct"] for m in outils.majorations_applicables(
            ["depose_totale", "etage_sans_ascenseur", "hyper_centre_abf"])}
        self.assertEqual(pct, {"MAJ-CHNT-DEPOSE-07": 25, "MAJ-CHNT-ACCES-08": 15, "MAJ-CHNT-CENTRE-09": 10})
        self.assertEqual(outils.majorations_applicables([]), [])

    def test_accords_qui_expirent(self):
        self.assertEqual(len(outils.accords_qui_expirent(30, JOUR)), 5)
        self.assertEqual([a["accord_id"] for a in outils.accords_qui_expirent(5, JOUR)], ["ACC-MILLETPORTESFENETRES"])

    def test_chunks_proches_retrouvent_les_sources_attendues(self):
        for cas in charger("questions"):
            with self.subTest(cas=cas["id"]):
                ids = {c["id"] for c in outils.chunks_proches(cas["question"])}
                self.assertLessEqual(set(cas["sources_attendues"]), ids)

    def test_question_de_tva_amene_les_taux_du_logement(self):
        ids = {c["id"] for c in outils.chunks_proches("Quelle TVA pour une porte alu dans un appartement de 2025 ?")}
        self.assertLessEqual({"TVA-RENO-STD-05", "TVA-NEUF-AGENC-06", "RGE-PORTE-03"}, ids)

    def test_aucun_mot_connu(self):
        self.assertEqual(outils.chunks_proches("xylophone zébré ?"), [])


class GardeFous(unittest.TestCase):
    QUESTION = "Quelle remise avons-nous chez K-Line ?"

    def repondre(self, **sortie):
        sortie = {"trouve": True, "reponse": "8 %.", "sources": ["ACC-KLINE"]} | sortie
        with mock.patch.object(rag, "appeler_llm", return_value=rag.ReponseLLM(**sortie)) as self.llm:
            return rag.repondre(self.QUESTION)

    def verifier_non_trouve(self, r):
        self.assertEqual(r, {"reponse": rag.NON_TROUVE, "sources": [], "trouve": False})

    def test_reponse_sourcee(self):
        r = self.repondre()
        self.assertTrue(r["trouve"])
        self.assertEqual([(s["type"], s["id"]) for s in r["sources"]], [("accord", "ACC-KLINE")])
        self.assertIn("8 %", r["sources"][0]["extrait"])

    def test_source_non_recuperee_retiree(self):
        # AGENC-DRESSING-10 existe dans le graphe, mais n'a pas été récupéré pour cette question.
        r = self.repondre(sources=["ACC-KLINE", "AGENC-DRESSING-10", "REGLE-INVENTEE", "ACC-KLINE"])
        self.assertEqual([s["id"] for s in r["sources"]], ["ACC-KLINE"])

    def test_sans_source_valable(self):
        self.verifier_non_trouve(self.repondre(sources=["REGLE-INVENTEE"]))
        self.verifier_non_trouve(self.repondre(sources=[]))

    def test_llm_ne_trouve_pas(self):
        self.verifier_non_trouve(self.repondre(trouve=False))

    def test_rien_de_recupere_le_llm_n_est_pas_appele(self):
        with mock.patch.object(rag, "appeler_llm") as llm:
            self.verifier_non_trouve(rag.repondre("xylophone zébré ?"))
        llm.assert_not_called()

    def test_document_avec_fichier_et_lignes(self):
        self.QUESTION = "Que dit la note de chantier Gaudin ?"
        source = self.repondre(sources=["note_01"])["sources"][0]
        self.assertEqual((source["type"], source["fichier"], source["page_ou_ligne"]),
                         ("document", "note_01.txt", "lignes 3 à 8"))

    def test_question_vide(self):
        with self.assertRaises(ValueError):
            rag.repondre("  ")


class ProduitPourLaTva(unittest.TestCase):
    """Même produit que le pré-devis, sauf si la question en nomme un autre."""

    def refs(self, question):
        return {c["id"] for c in rag._sans_doublons_tva(question, outils.chunks_proches(question))}

    def test_produit_du_pre_devis(self):
        refs = self.refs("Quelle TVA pour la baie alu des Gaudin ?")
        self.assertIn("KL-BAIE-ALU-02", refs)
        self.assertNotIn("BAIE-ALU-240", refs)

    def test_fournisseur_nomme(self):
        self.assertIn("BAIE-ALU-240", self.refs("Quelle TVA pour la baie alu Kpro ?"))

    def test_question_de_prix_inchangee(self):
        self.assertIn("BAIE-ALU-240", self.refs("Quel est le prix de la baie coulissante alu 240 ?"))


class TvaDansLesExtraits(unittest.TestCase):
    """Le LLM reçoit le taux calculé par le code, le même que celui du pré-devis."""

    def extrait(self, ref):
        return rag._extrait(next(c for c in outils.chunks_proches(ref) if c["id"] == ref))

    def test_porte_du_pre_devis(self):
        self.assertIn("5.5 %, règle RGE-PORTE-03. Produit du pré-devis.", self.extrait("KL-PORTE-ALU-03"))

    def test_porte_sans_performance(self):
        self.assertIn(" 10 %, règle TVA-RENO-STD-05. Produit non utilisé", self.extrait("PE-ALU"))


if __name__ == "__main__":
    unittest.main()
