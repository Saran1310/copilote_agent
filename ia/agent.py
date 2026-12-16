"""Agent de pré-devis : note de chantier -> pré-devis chiffré (POST /api/pre-devis, contrat §4).

1. Le LLM range la note dans une fiche (ia/extraction.py).
2. Le code associe chaque ouvrage à un produit du référentiel, puis calcule prix, pose, TVA
   et totaux à partir du graphe.

Un ouvrage sans produit sûr n'est pas chiffré : il part dans points_a_verifier.
"""

import csv
import re
import time
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from graphe import requetes
from graphe.construire_graphe import construire_graphe
from ia.extraction import extraire_notes
from ia.schemas import ChantierExtrait, Extraction, Ouvrage

DONNEES = Path(__file__).resolve().parents[1] / "data" / "clean"
CENTIME = Decimal("0.01")

NOMS = {"fenetre": "Fenêtre", "porte_fenetre": "Porte-fenêtre", "baie_coulissante": "Baie coulissante",
        "baie_galandage": "Baie à galandage", "porte_entree": "Porte d'entrée",
        "volet_roulant": "Volet roulant", "volet_battant": "Volet battant",
        "agencement": "Agencement", "autre": "Ouvrage"}
MAJORATIONS = {"depose_totale": "dépose totale", "etage_sans_ascenseur": "étage sans ascenseur",
               "hyper_centre_abf": "hyper-centre"}


# --- Petits outils ----------------------------------------------------------------------------

@lru_cache(maxsize=1)
def graphe():
    return construire_graphe()


def decimal(valeur) -> Decimal:
    return Decimal(str(valeur))


def arrondi(montant: Decimal) -> Decimal:
    return montant.quantize(CENTIME, ROUND_HALF_UP)


def nombre(valeur) -> str:
    """Sans zéros inutiles : 5.5, 10, 5.625."""
    return f"{decimal(valeur).normalize():f}"


def lire_csv(nom):
    with open(DONNEES / f"{nom}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def id_suivant(lignes, prefixe):
    numeros = [int(l["id"].removeprefix(prefixe)) for l in lignes if l["id"].startswith(prefixe)]
    return f"{prefixe}{max(numeros, default=0) + 1:03d}"


def booleen(texte):
    """Booléen d'un CSV de P1 ; None si la case est vide."""
    return None if not texte else texte.strip().lower() in ("1", "true")


# --- Ouvrage -> produit du référentiel -----------------------------------------------------------

def choisir_produit(o: Ouvrage):
    """(ref, None) si un seul produit du référentiel convient, sinon (None, raison)."""
    if o.forme_speciale:
        return None, f"forme spéciale ({o.forme_speciale}), absente du référentiel"
    if o.type == "fenetre":
        if o.materiau == "bois":
            return None, "chêne ou mélèze à préciser"
        if o.materiau == "inconnu":
            return None, "matériau à préciser"
        if o.vantaux is None:
            return None, "nombre de vantaux à préciser"
        ref = {("alu", 2): "KL-FEN-ALU-01", ("pvc", 2): "PVC-FEN-CONF-04",
               ("pvc", 1): "PVC-OSCILLO-015"}.get((o.materiau, o.vantaux))
        return (ref, None) if ref else (None, f"pas de modèle {o.materiau} à {o.vantaux} "
                                              f"{'vantail' if o.vantaux == 1 else 'vantaux'} dans le référentiel")
    if o.type == "volet_roulant":
        ref = {"electrique": "VR-ELEC-SOMFY-09", "solaire": "VR-SOLAIRE-BUB-08"}.get(o.motorisation)
        return (ref, None) if ref else (None, "motorisation électrique ou solaire à préciser")
    if o.type == "agencement":
        texte = sans_accents(o.texte_source)
        trouves = [ref for mot, ref in (("dressing", "AGENC-DRESSING-10"), ("biblioth", "AGENC-BIBLIO-12"))
                   if mot in texte]
        return (trouves[0], None) if len(trouves) == 1 else (None, "pas de produit sûr dans le référentiel")

    # (materiau, nombre de vantaux du modèle, ref)
    modeles = {"porte_fenetre": [("pvc", 2, "PVC-PORTE-FEN-05")],
               "baie_coulissante": [("alu", 2, "KL-BAIE-ALU-02")],
               "baie_galandage": [("alu", 1, "KL-BAIE-GALAND-14")],
               "porte_entree": [("alu", None, "KL-PORTE-ALU-03"), ("bois", None, "BOIS-PORTE-MASSIF-07")]}
    if o.type not in modeles:
        return None, "absent du référentiel"
    if o.materiau == "inconnu":
        return None, "matériau à préciser"
    for materiau, vantaux, ref in modeles[o.type]:
        if o.materiau == materiau and (vantaux is None or o.vantaux in (None, vantaux)):
            return ref, None
    return None, "pas de modèle équivalent dans le référentiel"


def sans_accents(texte):
    texte = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


# --- Client et chantier ------------------------------------------------------------------------

def mots_du_nom(nom):
    vides = {"m", "mme", "mr", "mlle", "et", "sci", "copro", "copropriete", "residence", "mairie",
             "de", "du", "des", "la", "le", "les", "l", "d"}
    return set(re.findall(r"[a-z0-9]+", sans_accents(nom))) - vides


def trouver_client(nom, client_id, points):
    clients = lire_csv("clients")
    if client_id:
        for c in clients:
            if c["id"] == client_id:
                return {"id": c["id"], "nom": c["nom"]}
        raise ValueError(f"Le client {client_id} n'existe pas.")
    mots = mots_du_nom(nom or "")
    trouves = [c for c in clients if mots and mots <= mots_du_nom(c["nom"])]
    if len(trouves) == 1:
        points.append(f"Client déduit de la note : {trouves[0]['nom']} ({trouves[0]['id']}), à confirmer.")
        return {"id": trouves[0]["id"], "nom": trouves[0]["nom"]}
    points.append(f"Client « {nom} » à identifier : pas de correspondance sûre dans la base." if nom
                  else "Client absent de la note.")
    return {"id": id_suivant(clients, "CLI-"), "nom": nom or "Client à préciser"}


def decrire_chantier(fiche: ChantierExtrait, chantier_id, client_id, points):
    """Le chantier au format du contrat, plus les conditions de pose et l'usage du local."""
    chantiers = lire_csv("chantiers")
    connu = {}
    if chantier_id:
        connu = next((c for c in chantiers if c["id"] == chantier_id), None)
        if connu is None:
            raise ValueError(f"Le chantier {chantier_id} n'existe pas.")
        if connu["client_id"] != client_id:
            points.append(f"Le chantier {chantier_id} est rattaché à un autre client dans la base.")
    else:
        points.append("Chantier non précisé : nouveau chantier supposé.")

    annee = fiche.annee_construction
    if annee is None and connu.get("annee_construction"):
        annee = int(connu["annee_construction"])
    plus_2_ans = booleen(connu.get("logement_plus_2_ans"))
    if annee is not None:
        plus_2_ans = requetes.ANNEE_EN_COURS - annee > 2

    conditions = []
    if fiche.etage is not None and fiche.etage >= 2 and fiche.ascenseur is None:
        points.append(f"Étage {fiche.etage} : ascenseur à vérifier (+15 % de pose s'il n'y en a pas).")
    if (fiche.etage is not None and fiche.etage >= 2 and fiche.ascenseur is False) \
            or (fiche.etage is None and booleen(connu.get("etage_sans_ascenseur"))):
        conditions.append("etage_sans_ascenseur")
    if fiche.hyper_centre_abf or (fiche.hyper_centre_abf is None and booleen(connu.get("hyper_centre_abf"))):
        conditions.append("hyper_centre_abf")

    usage = "habitation"
    if fiche.type_logement == "local_commercial":
        usage = "local_professionnel"
    elif fiche.partie_commerciale:
        points.append("Une partie est un local commercial : les ouvrages concernés passent à 20 % de TVA, "
                      "répartition à préciser.")
    return {"id": chantier_id or id_suivant(chantiers, "CHA-"),
            "ville": fiche.ville or connu.get("ville") or None,
            "annee_construction": annee, "logement_plus_2_ans": plus_2_ans}, conditions, usage


# --- Calcul --------------------------------------------------------------------------------------

def lignes_ouvrage(ref, o: Ouvrage, chantier, conditions, usage, points):
    """Les lignes produit et pose d'un ouvrage, et les règles appliquées."""
    G = graphe()
    p = G.nodes[requetes.produit(G, ref)]
    tva = requetes.quelle_tva(G, ref, chantier["annee_construction"], usage,
                              logement_plus_2_ans=chantier["logement_plus_2_ans"])
    points += tva["points_a_verifier"]
    if tva["regle"] == "RGE-FEN-01":
        points.append("Facteur Sw des fenêtres absent du référentiel : condition RGE (Sw >= 0,3) à confirmer.")

    accord = requetes.accord_du_produit(G, ref)
    actif = accord["statut"] in ("actif", "expire bientôt")
    if accord["statut"] == "expiré":
        points.append(f"{p['nom']} : accord {accord['accord_id']} expiré, achat sans remise.")
    if o.dimensions_cm:
        catalogue = [int(n) for n in re.findall(r"\d+", p["dimensions_standard"] or "")]
        if sorted(o.dimensions_cm) != sorted(catalogue):
            points.append(f"{p['nom']} : {' x '.join(map(str, o.dimensions_cm))} cm dans la note, "
                          f"{p['dimensions_standard']} au catalogue, prix à confirmer.")

    quantite, taux, accord_id = decimal(o.quantite), nombre(tva["taux"]), accord["accord_id"] if actif else None

    def ligne(type_ligne, designation, quantite, unite, prix, **autres):
        return {"type_ligne": type_ligne, "produit_ref": None, "designation": designation,
                "quantite": nombre(quantite), "unite": unite, "prix_unitaire_ht": str(arrondi(prix)),
                "remise_pct": "0.00", "accord_id": None, "taux_tva": taux,
                "total_ht": str(arrondi(quantite * prix))} | autres

    conditions = conditions + (["depose_totale"] if o.depose else [])
    majorations = requetes.majorations(G, conditions)
    coef = 1 + sum((decimal(m["pct"]) for m in majorations), Decimal(0)) / 100
    detail = "".join(f", {MAJORATIONS[G.nodes['regle:' + m['regle']]['declencheur']]} (+{m['pct']:g} %)"
                     for m in majorations)
    lignes = [
        ligne("produit", p["nom"], quantite, "u", decimal(p["prix_vente_ht"]),
              produit_ref=ref, accord_id=accord_id),
        ligne("pose", f"Pose : {p['nom']}{detail}", decimal(p["temps_pose_h"]) * quantite * coef, "h",
              decimal(p["taux_horaire_pose_ht"])),
    ]
    return lignes, [tva["regle"]] + [m["regle"] for m in majorations]


def calculer_totaux(lignes):
    """La TVA est arrondie une fois par taux, sur le total HT de ce taux."""
    par_taux = {}
    for l in lignes:
        par_taux[l["taux_tva"]] = par_taux.get(l["taux_tva"], Decimal(0)) + Decimal(l["total_ht"])
    ht = sum(par_taux.values(), Decimal(0))
    tva = sum((arrondi(base * Decimal(taux) / 100) for taux, base in par_taux.items()), Decimal(0))
    return {"total_ht": str(arrondi(ht)), "total_tva": str(arrondi(tva)), "total_ttc": str(arrondi(ht + tva))}


def chiffrer(fiche: Extraction, client_id=None, chantier_id=None) -> dict:
    """Le pré-devis d'une fiche déjà extraite. Aucun appel au LLM."""
    points = []
    client = trouver_client(fiche.chantier.client_nom, client_id, points)
    chantier, conditions, usage = decrire_chantier(fiche.chantier, chantier_id, client["id"], points)

    lignes, regles, deposes, sans_depose = [], [], [], []
    for o in fiche.ouvrages:
        ref, raison = choisir_produit(o)
        if ref and not o.quantite:
            ref, raison = None, "quantité à préciser"
        if ref is None:
            points.append(f"{NOMS[o.type]}, à chiffrer à la main : {raison} (note : « {o.texte_source} »).")
            continue
        nouvelles, ids = lignes_ouvrage(ref, o, chantier, conditions, usage, points)
        lignes += nouvelles
        regles += ids
        (deposes if o.depose else sans_depose).append(NOMS[o.type].lower())
    if deposes:
        autres = f" ; rien n'est compté pour : {', '.join(sans_depose)}" if sans_depose else ""
        points.append(f"Dépose comptée comme totale (+25 % de pose) pour : {', '.join(deposes)}{autres}. À confirmer.")
    chantier["depose_totale"] = bool(deposes)

    totaux = calculer_totaux(lignes)
    if not lignes:
        points.append("Aucun ouvrage n'a pu être chiffré : compléter la note.")
    budget = fiche.chantier.budget_max
    if budget and Decimal(totaux["total_ttc"]) > budget:
        points.append(f"Total TTC de {totaux['total_ttc']} € au-dessus du budget annoncé ({budget} €).")

    G = graphe()
    regles = [G.nodes[f"regle:{r}"] for r in dict.fromkeys(regles)]
    return {
        "id": id_suivant(lire_csv("devis"), "D2026-"),
        "statut": "a_valider",
        "client": client,
        "chantier": chantier,
        "lignes": lignes,
        "totaux": totaux,
        "regles_appliquees": [{"id": r["id"], "libelle": r["libelle"], "source": r["source"]} for r in regles],
        "mentions_obligatoires": [r["mention_obligatoire"] for r in regles],
        "points_a_verifier": list(dict.fromkeys(points + fiche.points_a_verifier)),
    }


def pre_devis(notes: str, client_id: str | None = None, chantier_id: str | None = None) -> dict:
    """Le pré-devis au format du contrat §4. Lève LLMErreur si le LLM échoue, ValueError si l'entrée est fausse."""
    debut = time.perf_counter()
    devis = chiffrer(extraire_notes(notes), client_id, chantier_id)
    devis["duree_ms"] = round((time.perf_counter() - debut) * 1000)
    return devis
