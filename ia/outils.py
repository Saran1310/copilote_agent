"""Les 5 outils de l'IA, un par requête du contrat (§3). Aucun n'appelle le LLM.

Ils lisent le graphe de P2. Si le groupe passe à Neo4j, seul ce fichier change.

1. prix_et_accord          prix, temps de pose, fournisseur et accord d'un produit
2. tva_applicable          taux de TVA d'un produit sur un chantier, avec la règle
3. majorations_applicables majorations du temps de pose d'un chantier
4. accords_qui_expirent    accords inactifs ou qui finissent bientôt
5. chunks_proches          textes les plus proches d'une question
"""

import csv
import math
import re
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from graphe import requetes
from graphe.construire_graphe import construire_graphe

RACINE = Path(__file__).resolve().parents[1]
NOTES = RACINE / "data" / "raw" / "3-Donnees-Ateliers-Michel-FICTIF" / "05-Notes-de-chantier"
VIEUX_DEVIS = RACINE / "data" / "clean" / "devis_pdf" / "lignes_extraites.csv"


@lru_cache(maxsize=1)
def graphe():
    return construire_graphe()


def decimal(valeur):
    return None if valeur is None else Decimal(str(valeur))


def sans_accents(texte):
    texte = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


# --- 1 à 4 : les données du graphe ------------------------------------------------------------

def prix_et_accord(ref: str, aujourd_hui: date | None = None) -> dict:
    G = graphe()
    p = G.nodes[requetes.produit(G, ref)]
    accord = requetes.accord_du_produit(G, ref, aujourd_hui)
    return {
        "ref": ref,
        "nom": p["nom"],
        "dimensions_standard": p["dimensions_standard"],
        "prix_vente_ht": decimal(p["prix_vente_ht"]),
        "temps_pose_h": decimal(p["temps_pose_h"]),
        "taux_horaire_pose_ht": decimal(p["taux_horaire_pose_ht"]),
        "fournisseur": G.nodes[requetes.fournisseur_du_produit(G, ref)]["nom"],
        "accord_id": accord["accord_id"],
        "accord_actif": accord["statut"] in ("actif", "expire bientôt"),
        "remise_pct": decimal(accord["remise_pct"]),
    }


def tva_applicable(ref: str, annee_construction: int | None = None, logement_plus_2_ans: bool | None = None,
                   local_professionnel: bool = False) -> dict:
    r = requetes.quelle_tva(graphe(), ref, annee_construction,
                            "local_professionnel" if local_professionnel else "habitation",
                            logement_plus_2_ans=logement_plus_2_ans)
    return {"taux": decimal(r["taux"]), "regle": r["regle"], "raison": r["raison"],
            "mention_obligatoire": r["mention_obligatoire"], "points_a_verifier": r["points_a_verifier"]}


def majorations_applicables(conditions: list[str]) -> list[dict]:
    """conditions : depose_totale, etage_sans_ascenseur, hyper_centre_abf."""
    G = graphe()
    return [{"regle": m["regle"], "pct": decimal(m["pct"]), "condition": G.nodes[f"regle:{m['regle']}"]["declencheur"],
             "mention_obligatoire": m["mention_obligatoire"]} for m in requetes.majorations(G, conditions)]


def accords_qui_expirent(jours: int = 30, aujourd_hui: date | None = None) -> list[dict]:
    return requetes.alertes(graphe(), aujourd_hui, jours)


# --- 5 : la recherche de textes ------------------------------------------------------------------
# Recherche par mots (BM25), sans embeddings : une soixantaine de textes courts suffit (contrat §6).

VIDES = set("a au aux avec ce ces dans de des du elle en est et il ils je la le les leur lui ma mais me mes "
            "mon ne nos notre nous on ou par pas pour qu que quel quelle quelles quels qui sa se ses son sur "
            "ta te tes tu un une vos votre vous y t l d c s j n m avons avez ont chez quoi comment combien "
            "dois faut plus moins jusqu quand fait faire sera sont".split())
# Mots de Bruno -> mots du référentiel.
SYNONYMES = {"commercial": ["professionnel", "locaux"], "commerce": ["professionnel", "locaux"],
             "bureau": ["professionnel", "locaux"], "boutique": ["professionnel", "locaux"],
             "maison": ["logement"], "appartement": ["logement"], "reduction": ["remise"], "rabais": ["remise"],
             "uw": ["thermique"], "ud": ["thermique"], "isolant": ["thermique"], "cout": ["prix"],
             "tarif": ["prix"], "neuf": ["neufs"], "vr": ["volet", "roulant"], "fen": ["fenetre"]}


def mots(texte):
    """Mots utiles, sans accents ni pluriel."""
    res = []
    for m in re.findall(r"[a-z0-9]+(?:[.,]\d+)?", sans_accents(texte)):
        if m in VIDES:
            continue
        res.append(m[:-1] if len(m) > 3 and m[-1] in "sx" else m)
    return res


def _chunks_du_graphe(aujourd_hui):
    G = graphe()
    for n, d in G.nodes(data=True):
        if d["type"] == "Regle":
            texte = f"{d['libelle']}. Condition : {d['condition']}. "
            # Le taux écrit sur les majorations est ignoré (contrat §4).
            texte += (f"Majoration du temps de pose : +{d['majoration_pct']:g} %. " if d["type_regle"] == "MAJORATION"
                      else f"TVA : {d['taux_tva']:g} %. ")
            texte += f"Mention obligatoire sur le devis : {d['mention_obligatoire']}. Source : {d['source']}."
            yield {"type": "regle", "id": d["id"], "libelle": d["libelle"], "texte": texte, "noeud": n}
        elif d["type"] == "Produit":
            mesure = {"Portes d'entrée": "Ud", "Volets Roulants": "Delta R"}.get(d["categorie"], "Uw")
            fournisseur = G.nodes[requetes.fournisseur_du_produit(G, d["ref"])]["nom"]
            infos = [f"{d['nom']} ({d['ref']})", f"Catégorie : {d['categorie']}", f"Fournisseur : {fournisseur}",
                     f"Prix de vente : {d['prix_vente_ht']:g} € HT", f"Prix d'achat : {d['prix_achat_ht']:g} € HT"]
            if d["coef_thermique"] is not None:
                infos.append(f"Performance thermique : {mesure} = {d['coef_thermique']:g}")
            if d["temps_pose_h"] is not None:
                infos.append(f"Temps de pose : {d['temps_pose_h']:g} h à {d['taux_horaire_pose_ht']:g} € HT de l'heure")
            if d["dimensions_standard"]:
                infos.append(f"Dimensions standard : {d['dimensions_standard']}")
            infos.append(f"Source : {d['source']}" if d["source"] else "Source : tarifs personnels de Bruno")
            yield {"type": "produit", "id": d["ref"], "libelle": d["nom"], "texte": ". ".join(infos) + ".", "noeud": n}
        elif d["type"] == "Accord":
            nom = G.nodes[requetes.precedents(G, n, "ACCORDE")[0]]["nom"]
            fin = date.fromisoformat(d["date_fin"])
            etat = (f"remise de {d['remise_pct']:g} % sur le prix d'achat, valable jusqu'au {fin:%d/%m/%Y}"
                    if d["actif"] and fin >= aujourd_hui else f"expiré depuis le {fin:%d/%m/%Y}, aucune remise")
            yield {"type": "accord", "id": d["id"], "libelle": f"Accord {nom}",
                   "texte": f"Accord fournisseur avec {nom} : {etat}.", "noeud": n}
        elif d["type"] == "Fournisseur":
            refs = ", ".join(G.nodes[p]["ref"] for p in requetes.voisins(G, n, "FOURNIT"))
            sans = "" if requetes.voisins(G, n, "ACCORDE") else " Pas d'accord de remise."
            yield {"type": "fournisseur", "id": d["id"], "libelle": d["nom"],
                   "texte": f"Fournisseur {d['nom']}. Produits : {refs}.{sans}", "noeud": n}


def _chunks_des_documents():
    for f in sorted(NOTES.glob("*.txt")):
        # La première ligne est le bandeau « DONNÉES FICTIVES ».
        lignes = f.read_text(encoding="utf-8").splitlines()
        contenu = [(i, l.strip()) for i, l in enumerate(lignes, 1) if l.strip() and not l.startswith("[")]
        yield {"type": "document", "id": f.stem, "libelle": f"Note de chantier {f.stem}", "noeud": None,
               "texte": " / ".join(l for _, l in contenu), "fichier": f.name,
               "page_ou_ligne": f"lignes {contenu[0][0]} à {contenu[-1][0]}"}
    with open(VIEUX_DEVIS, encoding="utf-8", newline="") as f:
        devis = {}
        for l in csv.DictReader(f):
            devis.setdefault(l["fichier"], []).append(l)
    for fichier, lignes in devis.items():
        detail = " ; ".join(f"{l['quantite_source'] or ''} {l['designation']} {l['total_ht_source']} HT, "
                            f"TVA {l['taux_tva_source']}".strip() for l in lignes)
        yield {"type": "document", "id": Path(fichier).stem, "libelle": f"Ancien devis {lignes[0]['numero_pdf']}",
               "texte": f"Ancien devis pour {lignes[0]['client_pdf']} ({lignes[0]['ville_pdf']}) : {detail}",
               "noeud": None, "fichier": fichier, "page_ou_ligne": "p. 1"}


@lru_cache(maxsize=1)
def _index(aujourd_hui):
    # Un index par jour : le texte des accords dépend de leur date de fin.
    chunks = list(_chunks_du_graphe(aujourd_hui)) + list(_chunks_des_documents())
    comptes = [Counter(mots(c["texte"] + " " + c["id"])) for c in chunks]
    presence = Counter(m for c in comptes for m in c)
    idf = {m: math.log(1 + (len(chunks) - n + 0.5) / (n + 0.5)) for m, n in presence.items()}
    return chunks, comptes, idf, sum(c.total() for c in comptes) / len(chunks)


def chunks_proches(question: str, k: int = 8) -> list[dict]:
    """Les k textes les plus proches, puis ceux que le graphe relie à ces produits.

    Une liste vide veut dire qu'aucun mot de la question n'est connu.
    """
    chunks, comptes, idf, moyenne = _index(date.today())
    cherches = set(mots(question))
    cherches |= {s for m in cherches for s in SYNONYMES.get(m, [])}

    def score(compte):
        longueur = 1.5 * (0.25 + 0.75 * compte.total() / moyenne)
        return sum(idf[m] * compte[m] * 2.5 / (compte[m] + longueur) for m in cherches if m in compte)

    classes = sorted(((score(c), i) for i, c in enumerate(comptes)), key=lambda x: (-x[0], x[1]))
    trouves = [chunks[i] for s, i in classes[:k] if s > 0]

    # Le graphe complète la recherche : un produit amène ses règles de TVA et son accord.
    G, par_noeud = graphe(), {c["noeud"]: c for c in chunks if c["noeud"]}
    for c in list(trouves):
        if c["type"] == "produit":
            fournisseur = requetes.fournisseur_du_produit(G, c["id"])
            for n in requetes.precedents(G, c["noeud"], "S_APPLIQUE_A") + requetes.voisins(G, fournisseur, "ACCORDE"):
                if par_noeud[n] not in trouves:
                    trouves.append(par_noeud[n])
    # Le taux dépend aussi du logement : les règles à 10 et 20 % servent à toute question de TVA.
    if trouves and "tva" in cherches:
        trouves += [c for c in chunks if c["id"].startswith("TVA-") and c not in trouves]
    return trouves
