"""Le calcul du pré-devis, sans réseau ni clé : on part des fiches attendues des 4 notes."""

import unittest
from decimal import Decimal
from typing import get_args
from unittest import mock

from ia import agent
from ia.schemas import Extraction
from ia.tests.test_extraction import CHANTIER_VIDE, OUVRAGE_VIDE, fiche_parfaite
from ia.tests.verifier import charger, verifier_pre_devis


def fiche(*ouvrages, **chantier):
    return Extraction.model_validate({"chantier": CHANTIER_VIDE | chantier, "points_a_verifier": [],
                                      "ouvrages": [OUVRAGE_VIDE | o for o in ouvrages]})


FENETRE = {"type": "fenetre", "materiau": "pvc", "vantaux": 2, "quantite": 1}


class ClientOublieParLeLLM(unittest.TestCase):
    def test_retrouve_dans_la_note(self):
        for notes, attendu in [("Rouxel mémo vocal : porte alu", "CLI-006"), ("Durand, porte alu", None)]:
            with self.subTest(notes=notes), mock.patch.object(agent, "extraire_notes", return_value=fiche(FENETRE)):
                devis = agent.pre_devis(notes)
                (self.assertEqual(devis["client"]["id"], attendu) if attendu
                 else self.assertIn("Client absent de la note.", devis["points_a_verifier"]))


class LesQuatreNotes(unittest.TestCase):
    def setUp(self):
        self.devis = {}
        for cas in charger("pre_devis"):
            extraite = Extraction.model_validate(fiche_parfaite(cas))
            for o in extraite.ouvrages:
                o.forme_speciale = o.forme_speciale and "cintrée"
            with mock.patch.object(agent, "extraire_notes", return_value=extraite):
                self.devis[cas["id"]] = cas, agent.pre_devis(cas["notes"])

    def test_conformes_au_jeu_de_cas(self):
        for nom, (cas, devis) in self.devis.items():
            with self.subTest(cas=nom):
                self.assertEqual(verifier_pre_devis(cas, devis), [])

    def test_gaudin_calcule_a_la_main(self):
        # Baie 1470 + pose 4,5 h x 1,25 x 55 = 309,38 ; fenêtre 435 + 2 h x 55 = 110 ;
        # volets 3 x 710,50 = 2131,50 + 6 h x 55 = 330. Total HT 4785,88 ; TVA 5,5 % = 263,22.
        devis = self.devis["N01-Gaudin"][1]
        self.assertEqual([l["total_ht"] for l in devis["lignes"]],
                         ["1470.00", "309.38", "435.00", "110.00", "2131.50", "330.00"])
        self.assertEqual(devis["totaux"], {"total_ht": "4785.88", "total_tva": "263.22", "total_ttc": "5049.10"})
        self.assertEqual(devis["client"], {"id": "CLI-003", "nom": "M. et Mme Gaudin"})

    def test_etage_sans_ascenseur(self):
        pose = self.devis["N02-Pasquier"][1]["lignes"][1]
        self.assertEqual((pose["quantite"], pose["total_ht"]), ("6.9", "379.50"))  # 3 x 2 h x 1,15 x 55

    def test_rien_d_invente_pour_tilleuls(self):
        devis = self.devis["N03-Tilleuls"][1]
        self.assertEqual(devis["lignes"], [])
        self.assertEqual(devis["totaux"]["total_ttc"], "0.00")
        self.assertEqual(devis["client"]["id"], "CLI-012")


class Calcul(unittest.TestCase):
    def test_exemple_du_contrat(self):
        # Contrat §4 : fenêtre 435 + pose 2,5 h x 55 = 137,50, TVA 31,49, TTC 603,99.
        devis = agent.chiffrer(fiche(FENETRE | {"depose": True}, annee_construction=1978))
        self.assertEqual(devis["totaux"], {"total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99"})

    def test_taux_de_tva(self):
        solaire = {"type": "volet_roulant", "motorisation": "solaire", "quantite": 1}
        dressing = {"type": "agencement", "texte_source": "un dressing", "quantite": 1}
        for ouvrage, chantier, taux in [
            (FENETRE, {"annee_construction": 1978}, "5.5"),
            (FENETRE, {"annee_construction": 2025}, "20"),
            (FENETRE, {"type_logement": "local_commercial"}, "20"),
            (solaire, {"annee_construction": 1978}, "10"),
            (dressing, {"annee_construction": 1978}, "20"),
        ]:
            with self.subTest(ouvrage=ouvrage["type"], **chantier):
                lignes = agent.chiffrer(fiche(ouvrage, **chantier))["lignes"]
                self.assertEqual({l["taux_tva"] for l in lignes}, {taux})

    def test_plusieurs_taux(self):
        lignes = [{"taux_tva": "5.5", "total_ht": "100.00"}, {"taux_tva": "20", "total_ht": "50.00"}]
        self.assertEqual(agent.calculer_totaux(lignes),
                         {"total_ht": "150.00", "total_tva": "15.50", "total_ttc": "165.50"})

    def test_toutes_les_refs_existent_dans_le_graphe(self):
        champs = agent.Ouvrage.model_fields
        refs = set()
        for type_ in get_args(champs["type"].annotation):
            for materiau in get_args(champs["materiau"].annotation):
                for motorisation in get_args(champs["motorisation"].annotation):
                    for vantaux in (None, 1, 2, 3):
                        for texte in ("dressing", "bibliothèque", ""):
                            refs.add(agent.choisir_produit(agent.Ouvrage.model_validate(OUVRAGE_VIDE | {
                                "type": type_, "materiau": materiau, "motorisation": motorisation,
                                "vantaux": vantaux, "texte_source": texte}))[0])
        G = agent.graphe()
        for ref in refs - {None}:
            self.assertEqual(G.nodes[f"produit:{ref}"]["catalogue"], "referentiel")
        self.assertEqual(len(refs - {None}), 12)  # les 14, moins les 2 fenêtres bois (chêne ou mélèze : à préciser)


class ClientEtChantier(unittest.TestCase):
    def test_ids_donnes(self):
        devis = agent.chiffrer(fiche(FENETRE), client_id="CLI-001", chantier_id="CHA-003")
        self.assertEqual(devis["client"]["id"], "CLI-001")
        self.assertEqual((devis["chantier"]["id"], devis["chantier"]["ville"]), ("CHA-003", "Brissac"))
        # La base note « étage sans ascenseur » pour ce chantier.
        self.assertIn("MAJ-CHNT-ACCES-08", [r["id"] for r in devis["regles_appliquees"]])

    def test_ids_inconnus(self):
        for ids in ({"client_id": "CLI-999"}, {"chantier_id": "CHA-999"}):
            with self.subTest(**ids), self.assertRaises(ValueError):
                agent.chiffrer(fiche(FENETRE), **ids)

    def test_client_inconnu_ou_absent(self):
        for nom in ("Dupont", None):
            with self.subTest(nom=nom):
                devis = agent.chiffrer(fiche(FENETRE, client_nom=nom))
                self.assertEqual(devis["client"]["id"], "CLI-013")
                self.assertTrue(any("Client" in p for p in devis["points_a_verifier"]))

    def test_budget_depasse(self):
        devis = agent.chiffrer(fiche(FENETRE, budget_max=100))
        self.assertTrue(any("budget" in p for p in devis["points_a_verifier"]))
        self.assertGreater(Decimal(devis["totaux"]["total_ttc"]), 100)


if __name__ == "__main__":
    unittest.main()
