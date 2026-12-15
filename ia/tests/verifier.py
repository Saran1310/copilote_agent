"""Compare une sortie du RAG ou de l'agent à un cas de test.

Chaque fonction rend la liste des écarts : une liste vide veut dire que le cas passe.
Les formats suivis sont ceux de docs/contrats.md (POST /api/questions et POST /api/pre-devis).
"""

import json
from decimal import Decimal
from pathlib import Path

DOSSIER_CAS = Path(__file__).parent / "cas"
DELAI_MAX_MS = 60_000


def charger(nom):
    """Charge ia/tests/cas/<nom>.json et rend la liste des cas."""
    with open(DOSSIER_CAS / f"{nom}.json", encoding="utf-8") as f:
        return json.load(f)["cas"]


def _contient(texte, alternatives):
    texte = texte.lower()
    return any(a.lower() in texte for a in alternatives)


def verifier_reponse(cas, sortie):
    """Écarts entre une réponse de POST /api/questions et le cas attendu."""
    ecarts = []
    for cle in ("reponse", "sources", "trouve"):
        if cle not in sortie:
            ecarts.append(f"champ « {cle} » absent")
    if ecarts:
        return ecarts

    if sortie["trouve"] != cas["trouve"]:
        ecarts.append(f"trouve = {sortie['trouve']}, attendu {cas['trouve']}")
    if sortie["trouve"] and not sortie["sources"]:
        ecarts.append("réponse trouvée sans aucune source")
    if not sortie["trouve"] and sortie["sources"]:
        ecarts.append("non trouvé mais des sources sont citées")

    ids = {s.get("id") for s in sortie["sources"]}
    for attendu in cas["sources_attendues"]:
        if attendu not in ids:
            ecarts.append(f"source {attendu} non citée")
    for interdit in cas["sources_interdites"]:
        if interdit in ids:
            ecarts.append(f"source {interdit} citée à tort")
    for alternatives in cas["doit_contenir"]:
        if not _contient(sortie["reponse"], alternatives):
            ecarts.append(f"la réponse ne contient aucun de {alternatives}")
    return ecarts


def verifier_pre_devis(cas, sortie):
    """Écarts entre une sortie de POST /api/pre-devis et le cas attendu."""
    ecarts = []
    for cle in ("lignes", "regles_appliquees", "points_a_verifier", "totaux", "duree_ms"):
        if cle not in sortie:
            ecarts.append(f"champ « {cle} » absent")
    if ecarts:
        return ecarts

    produits = {}
    for ligne in sortie["lignes"]:
        if ligne.get("type_ligne") == "produit" and ligne.get("produit_ref"):
            produits.setdefault(ligne["produit_ref"], []).append(ligne)

    for attendu in cas["lignes_attendues"]:
        ref = attendu["produit_ref"]
        if ref not in produits:
            ecarts.append(f"ligne {ref} absente")
            continue
        quantite = sum(Decimal(str(l["quantite"])) for l in produits[ref])
        if quantite != Decimal(str(attendu["quantite"])):
            ecarts.append(f"{ref} : quantité {quantite}, attendu {attendu['quantite']}")
        taux = {Decimal(str(l["taux_tva"])) for l in produits[ref]}
        if taux != {Decimal(str(attendu["taux_tva"]))}:
            ecarts.append(f"{ref} : TVA {sorted(taux)}, attendu {attendu['taux_tva']}")

    for interdit in cas["produits_interdits"]:
        if interdit in produits:
            ecarts.append(f"produit {interdit} chiffré à tort")

    regles = {r.get("id") for r in sortie["regles_appliquees"]}
    for attendue in cas["regles_attendues"]:
        if attendue not in regles:
            ecarts.append(f"règle {attendue} non appliquée")
    for interdite in cas["regles_interdites"]:
        if interdite in regles:
            ecarts.append(f"règle {interdite} appliquée à tort")

    points = " | ".join(sortie["points_a_verifier"])
    for alternatives in cas["points_a_verifier"]:
        if not _contient(points, alternatives):
            ecarts.append(f"aucun point à vérifier ne parle de {alternatives}")

    if not isinstance(sortie["duree_ms"], int) or sortie["duree_ms"] >= DELAI_MAX_MS:
        ecarts.append(f"duree_ms = {sortie['duree_ms']}, attendu un entier sous {DELAI_MAX_MS}")
    return ecarts


def _champ_egal(attendu, obtenu):
    """Texte : l'attendu doit être contenu dans l'obtenu. Le reste : égalité stricte."""
    if isinstance(attendu, str) and isinstance(obtenu, str):
        return attendu.lower() in obtenu.lower()
    return attendu == obtenu


def _ecarts_champs(attendu, obtenu, prefixe):
    return [f"{prefixe} : {champ} = {obtenu.get(champ)!r}, attendu {valeur!r}"
            for champ, valeur in attendu.items() if not _champ_egal(valeur, obtenu.get(champ))]


def verifier_extraction(cas, sortie):
    """Écarts entre la fiche extraite d'une note (ia.schemas.Extraction, en dict) et le cas attendu.

    Seuls les champs écrits dans `extraction_attendue` sont comparés.
    """
    attendue = cas["extraction_attendue"]
    ecarts = _ecarts_champs(attendue["chantier"], sortie["chantier"], "chantier")

    restants = list(sortie["ouvrages"])
    for ouvrage in attendue["ouvrages"]:
        candidats = [o for o in restants if o["type"] == ouvrage["type"]]
        if not candidats:
            ecarts.append(f"ouvrage {ouvrage['type']} absent")
            continue
        # Deux ouvrages du même type : on prend celui qui ressemble le plus.
        proche = min(candidats, key=lambda o: len(_ecarts_champs(ouvrage, o, "")))
        restants.remove(proche)
        ecarts += _ecarts_champs(ouvrage, proche, ouvrage["type"])
    ecarts += [f"ouvrage {o['type']} en trop" for o in restants]

    points = " | ".join(sortie["points_a_verifier"])
    for alternatives in attendue["points_a_verifier"]:
        if not _contient(points, alternatives):
            ecarts.append(f"aucun point à vérifier ne parle de {alternatives}")
    return ecarts
