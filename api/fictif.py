"""Réponses fictives, recopiées des exemples du contrat (section 4).

Il ne reste que les routes qui passent par l'IA (pré-devis, validation,
questions, brief) : elles seront remplacées au ticket #52. Tableau de bord,
devis et alertes lisent les vraies données (api/donnees.py).
"""

import copy

PRE_DEVIS = {
    "id": "D2026-096",
    "statut": "a_valider",
    "client": {"id": "CLI-007", "nom": "M. et Mme Gaudin"},
    "chantier": {"id": "CHA-031", "ville": "Beaucouzé", "annee_construction": 1978,
                 "logement_plus_2_ans": True, "depose_totale": True},
    "lignes": [
        {
            "id": 1,
            "type_ligne": "produit",
            "produit_ref": "PVC-FEN-CONF-04",
            "designation": "Fenêtre PVC 2 vantaux profil Elegant ThermoFibra",
            "quantite": "1",
            "unite": "u",
            "prix_unitaire_ht": "435.00",
            "remise_pct": "0.00",
            "accord_id": "ACC-DECEUNINCK",
            "taux_tva": "5.5",
            "total_ht": "435.00",
        },
        {
            "id": 2,
            "type_ligne": "pose",
            "produit_ref": None,
            "designation": "Pose fenêtre PVC, dépose totale (+25 %)",
            "quantite": "2.5",
            "unite": "h",
            "prix_unitaire_ht": "55.00",
            "remise_pct": "0.00",
            "accord_id": None,
            "taux_tva": "5.5",
            "total_ht": "137.50",
        },
    ],
    "totaux": {"total_ht": "572.50", "total_tva": "31.49", "total_ttc": "603.99"},
    "regles_appliquees": [
        {"id": "RGE-FEN-01", "libelle": "Eligibilité RGE Fenêtres",
         "source": "CGI Art. 278-0 bis A / CITE-MaPrimeRénov 2026"},
        {"id": "MAJ-CHNT-DEPOSE-07", "libelle": "Majoration Dépose Totale",
         "source": "DTU 36.5 Mise en œuvre des fenêtres"},
    ],
    "mentions_obligatoires": [
        "Fourniture et pose de fenêtres certifiées RGE - Uw <= 1.3 W/m²K, Sw >= 0.3 - TVA 5,5% art. 278-0 bis A du CGI",
        "Dépose complète de l'ancien dormant y compris raccords d'étanchéité et finitions périphériques (+25% temps MO)",
    ],
    "points_a_verifier": [
        "Facteur Sw de la fenêtre absent du référentiel : condition RGE à confirmer.",
        "Baie alu 240 : pas de produit équivalent sûr dans le référentiel, non chiffrée.",
    ],
    "duree_ms": 18400,
}

REPONSE_QUESTION = {
    "reponse": ("La TVA est de 5,5 % si les fenêtres ont un Uw inférieur ou égal à 1,30 W/m²K "
                "et un Sw d'au moins 0,3, car le logement a plus de 2 ans. Sinon, c'est 10 %."),
    "sources": [
        {"type": "regle", "id": "RGE-FEN-01", "libelle": "Eligibilité RGE Fenêtres",
         "extrait": ("Remplacement fenêtres ou portes-fenêtres dans logement > 2 ans "
                     "avec Uw <= 1.30 W/m²K et Sw >= 0.3")},
        {"type": "regle", "id": "TVA-RENO-STD-05", "libelle": "TVA Rénovation Non-RGE", "extrait": "…"},
    ],
    "trouve": True,
}

BRIEF = {
    "date": "2026-12-18",
    "texte": "Bonjour Bruno. 4 accords expirent le 31/12, 3 devis à valider…",
    "alertes": [],
    "devis_a_valider": [],
}


def copie(objet):
    """Renvoie une copie, pour qu'une route ne modifie jamais les exemples."""
    return copy.deepcopy(objet)
