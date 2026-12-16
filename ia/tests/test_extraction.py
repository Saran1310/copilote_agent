"""Vérifie les fiches attendues, l'outil de comparaison et l'appel au LLM, sans réseau ni clé."""

import copy
import json
import os
import unittest
from unittest import mock

import anthropic
import httpx2
from google import genai
from google.genai import types

from ia import llm
from ia.extraction import extraire_notes
from ia.schemas import ChantierExtrait, Extraction, Ouvrage
from ia.tests.verifier import charger, verifier_extraction

OUVRAGE_VIDE = {"texte_source": "", "type": "autre", "quantite": None, "materiau": "inconnu", "vantaux": None,
                "motorisation": "inconnu", "forme_speciale": None, "dimensions_cm": [], "couleur": None,
                "piece": None, "depose": False}
CHANTIER_VIDE = {"client_nom": None, "ville": None, "type_logement": "inconnu", "partie_commerciale": False,
                 "annee_construction": None, "etage": None, "ascenseur": None, "hyper_centre_abf": None,
                 "budget_max": None, "delai": None}


def fiche_parfaite(cas):
    """Une sortie de LLM qui remplit exactement la fiche attendue."""
    attendue = cas["extraction_attendue"]
    return Extraction.model_validate({
        "chantier": CHANTIER_VIDE | attendue["chantier"],
        "ouvrages": [OUVRAGE_VIDE | o for o in attendue["ouvrages"]],
        "points_a_verifier": [alternatives[0] for alternatives in attendue["points_a_verifier"]],
    }).model_dump()


class FichesAttendues(unittest.TestCase):
    def test_champs_et_valeurs_du_schema(self):
        for cas in charger("pre_devis"):
            with self.subTest(cas=cas["id"]):
                attendue = cas["extraction_attendue"]
                self.assertLessEqual(set(attendue["chantier"]), set(ChantierExtrait.model_fields))
                for ouvrage in attendue["ouvrages"]:
                    self.assertLessEqual(set(ouvrage), set(Ouvrage.model_fields))
                self.assertEqual(verifier_extraction(cas, fiche_parfaite(cas)), [])


class OutilDeComparaison(unittest.TestCase):
    def setUp(self):
        self.cas = {c["id"]: c for c in charger("pre_devis")}

    def test_ordre_des_ouvrages_indifferent(self):
        cas = self.cas["N02-Pasquier"]
        fiche = fiche_parfaite(cas)
        fiche["ouvrages"].reverse()
        self.assertEqual(verifier_extraction(cas, fiche), [])

    def test_erreurs_reperees(self):
        cas = self.cas["N02-Pasquier"]
        fiche = fiche_parfaite(cas)
        fiche["chantier"]["ascenseur"] = None
        fiche["ouvrages"][0]["quantite"] = 4
        fiche["ouvrages"].append(copy.deepcopy(OUVRAGE_VIDE))
        self.assertEqual(verifier_extraction(cas, fiche), [
            "chantier : ascenseur = None, attendu False",
            "fenetre : quantite = 4, attendu 3",
            "ouvrage autre en trop",
        ])

    def test_ouvrage_oublie(self):
        cas = self.cas["N04-Rouxel"]
        fiche = fiche_parfaite(cas)
        fiche["ouvrages"].pop()
        self.assertEqual(verifier_extraction(cas, fiche), ["ouvrage volet_battant absent"])


class AppelAuLLM(unittest.TestCase):
    """Le vrai SDK, avec un faux serveur à la place d'internet."""

    def setUp(self):
        self.requetes = []
        env = {"LLM_PROVIDER": "claude", "LLM_API_KEY": "cle-de-test", "LLM_MODEL": ""}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)

    def serveur(self, repondre):
        def traiter(requete):
            self.requetes.append(requete)
            return repondre(requete)

        client = anthropic.Anthropic(api_key="cle-de-test", max_retries=0,
                                     http_client=httpx2.Client(transport=httpx2.MockTransport(traiter)))
        patch = mock.patch.object(llm, "_client_claude", return_value=client)
        patch.start()
        self.addCleanup(patch.stop)

    def message(self, texte, arret="end_turn"):
        return lambda _: httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": texte}] if texte else [],
            "stop_reason": arret, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})

    def test_note_envoyee_et_fiche_rendue(self):
        cas = charger("pre_devis")[0]
        self.serveur(self.message(json.dumps(fiche_parfaite(cas))))
        fiche = extraire_notes(cas["notes"])
        self.assertIsInstance(fiche, Extraction)
        self.assertEqual(verifier_extraction(cas, fiche.model_dump()), [])

        corps = json.loads(self.requetes[0].content)
        self.assertEqual(corps["model"], "claude-opus-5-5")
        self.assertIn("visite Gaudin", corps["messages"][0]["content"])
        self.assertEqual(corps["output_config"]["effort"], "medium")
        self.assertEqual(corps["output_config"]["format"]["type"], "json_schema")

    def test_modele_lu_dans_le_env(self):
        self.serveur(self.message(json.dumps(fiche_parfaite(charger("pre_devis")[0]))))
        with mock.patch.dict(os.environ, {"LLM_MODEL": "claude-haiku-5-5"}):
            extraire_notes("note")
        corps = json.loads(self.requetes[0].content)
        self.assertEqual(corps["model"], "claude-haiku-5-5")
        self.assertNotIn("fallbacks", corps)

    def test_delai_depasse(self):
        def trop_long(requete):
            raise httpx2.ReadTimeout("trop long", request=requete)
        self.serveur(trop_long)
        with self.assertRaises(llm.LLMDelaiDepasse):
            extraire_notes("note")

    def test_reponses_inutilisables(self):
        for texte, arret in [("", "refusal"), ('{"chantier": ', "max_tokens"), ("{}", "end_turn")]:
            with self.subTest(arret=arret):
                self.serveur(self.message(texte, arret))
                with self.assertRaises(llm.LLMErreur):
                    extraire_notes("note")

    def test_cle_refusee(self):
        self.serveur(lambda _: httpx2.Response(401, json={
            "type": "error", "error": {"type": "authentication_error", "message": "invalid"}}))
        with self.assertRaises(llm.LLMNonConfigure):
            extraire_notes("note")

    def test_configuration_incomplete(self):
        for env in ({"LLM_API_KEY": ""}, {"LLM_PROVIDER": "autre"}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env):
                with self.assertRaises(llm.LLMNonConfigure):
                    extraire_notes("note")

    def test_note_vide(self):
        with self.assertRaises(ValueError):
            extraire_notes("  \n")



class AppelAGemini(unittest.TestCase):
    def setUp(self):
        self.requetes = []
        env = {"LLM_PROVIDER": "gemini", "LLM_API_KEY": "cle-de-test", "LLM_MODEL": ""}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)

    def serveur(self, repondre):
        def traiter(requete):
            self.requetes.append(requete)
            return repondre(requete)

        client = genai.Client(api_key="cle-de-test", http_options=types.HttpOptions(
            httpx_client=httpx2.Client(transport=httpx2.MockTransport(traiter)),
            retry_options=types.HttpRetryOptions(attempts=1)))
        patch = mock.patch.object(llm, "_client_gemini", return_value=client)
        patch.start()
        self.addCleanup(patch.stop)

    def message(self, texte, arret="STOP"):
        return lambda _: httpx2.Response(200, json={"candidates": [
            {"content": {"role": "model", "parts": [{"text": texte}]}, "finishReason": arret}]})

    def test_note_envoyee_et_fiche_rendue(self):
        cas = charger("pre_devis")[0]
        self.serveur(self.message(json.dumps(fiche_parfaite(cas))))
        self.assertEqual(verifier_extraction(cas, extraire_notes(cas["notes"]).model_dump()), [])
        requete = self.requetes[0]
        self.assertIn(llm.MODELE_GEMINI, str(requete.url))
        self.assertNotIn("cle-de-test", str(requete.url))
        self.assertIn("visite Gaudin", requete.content.decode())

    def test_reponses_inutilisables(self):
        for texte, arret in [("", "SAFETY"), ('{"chantier": ', "MAX_TOKENS"), ("{}", "STOP")]:
            with self.subTest(arret=arret):
                self.serveur(self.message(texte, arret))
                with self.assertRaises(llm.LLMErreur):
                    extraire_notes("note")

    def test_erreurs_du_fournisseur(self):
        for code, attendue in [(401, llm.LLMNonConfigure), (404, llm.LLMNonConfigure), (429, llm.LLMErreur),
                               (503, llm.LLMErreur), (504, llm.LLMDelaiDepasse)]:
            with self.subTest(code=code):
                self.serveur(lambda _: httpx2.Response(code, json={"error": {"code": code, "message": "non"}}))
                with self.assertRaises(llm.LLMErreur) as contexte:
                    extraire_notes("note")
                self.assertIs(type(contexte.exception), attendue)

    def test_delai_depasse(self):
        def trop_long(requete):
            raise httpx2.ReadTimeout("trop long", request=requete)
        self.serveur(trop_long)
        with self.assertRaises(llm.LLMDelaiDepasse):
            extraire_notes("note")


class AppelAGroq(unittest.TestCase):
    def setUp(self):
        self.requetes = []
        env = {"LLM_PROVIDER": "groq", "LLM_API_KEY": "cle-de-test", "LLM_MODEL": ""}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(llm.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def serveur(self, repondre):
        def traiter(requete):
            self.requetes.append(requete)
            return repondre(requete)

        patch = mock.patch.object(llm, "_client_groq", side_effect=lambda cle: httpx2.Client(
            transport=httpx2.MockTransport(traiter)))
        patch.start()
        self.addCleanup(patch.stop)

    def message(self, texte, arret="stop"):
        return lambda _: httpx2.Response(200, json={"choices": [
            {"message": {"role": "assistant", "content": texte}, "finish_reason": arret}]})

    def test_note_envoyee_et_fiche_rendue(self):
        cas = charger("pre_devis")[0]
        self.serveur(self.message(json.dumps(fiche_parfaite(cas))))
        self.assertEqual(verifier_extraction(cas, extraire_notes(cas["notes"]).model_dump()), [])
        corps = json.loads(self.requetes[0].content)
        self.assertEqual(corps["model"], llm.MODELE_GROQ)
        self.assertIn("visite Gaudin", corps["messages"][1]["content"])
        self.assertTrue(corps["response_format"]["json_schema"]["strict"])

    def test_reponses_inutilisables(self):
        for texte, arret in [("", "stop"), ('{"chantier": ', "length"), ("{}", "stop")]:
            with self.subTest(texte=texte):
                self.serveur(self.message(texte, arret))
                with self.assertRaises(llm.LLMErreur):
                    extraire_notes("note")

    def test_erreurs_du_fournisseur(self):
        for code, attendue, appels in [(400, llm.LLMErreur, 1), (401, llm.LLMNonConfigure, 1),
                                       (404, llm.LLMNonConfigure, 1), (429, llm.LLMErreur, 2),
                                       (503, llm.LLMErreur, 2), (504, llm.LLMDelaiDepasse, 2)]:
            with self.subTest(code=code):
                self.requetes.clear()
                self.serveur(lambda _: httpx2.Response(code, json={"error": {"message": "non"}}))
                with self.assertRaises(llm.LLMErreur) as contexte:
                    extraire_notes("note")
                self.assertIs(type(contexte.exception), attendue)
                self.assertEqual(len(self.requetes), appels)

    def test_delai_depasse(self):
        def trop_long(requete):
            raise httpx2.ReadTimeout("trop long", request=requete)
        self.serveur(trop_long)
        with self.assertRaises(llm.LLMDelaiDepasse):
            extraire_notes("note")
        self.assertEqual(len(self.requetes), 2)


if __name__ == "__main__":
    unittest.main()
