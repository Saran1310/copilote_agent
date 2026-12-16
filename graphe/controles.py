"""
Contrôles qui croisent les données de Bruno (SQL de P1) avec les règles du graphe.

Les clients, chantiers, devis, poses et factures restent dans le SQL (contrat §1).
On ne les copie pas dans le graphe : on les lit dans data/clean/ (les CSV que
P1 charge dans la base) et on les confronte aux règles et accords du graphe.

Trois contrôles, chacun renvoie des alertes au format du contrat (§4,
GET /api/alertes) : id, type, niveau, message, cible, date_echeance.
On y ajoute "sources" (les règles ou accords du graphe qui justifient l'alerte).

1. tva_reduite_sans_preuve : devis à 5,5 % sans preuve que le logement a plus
   de 2 ans (ou avec un logement neuf), ou avec un produit qui n'a pas droit au 5,5 %.
2. accord_oublie : ligne de devis d'un fournisseur qui avait un accord actif
   à la date du devis, mais sans accord_id.
3. pose_depassee : pose dont les heures réelles dépassent nettement les heures prévues.
"""

import csv
from datetime import date
from pathlib import Path

try:  # importé comme paquet (API) ou comme script (tests de graphe/)
    from . import requetes as q
except ImportError:
    import requetes as q

DONNEES_SQL = Path(__file__).resolve().parent.parent / "data" / "clean"

STATUTS_IGNORES = {"refuse"}  # un devis refusé ne sera pas facturé
SEUIL_POSE_ATTENTION = 0.25   # +25 % d'heures
SEUIL_POSE_URGENT = 0.50      # +50 % d'heures


# ---------------------------------------------------------------------------
# Lecture des CSV de P1
# ---------------------------------------------------------------------------
def lire(dossier, nom):
    chemin = Path(dossier) / f"{nom}.csv"
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def nombre(texte):
    texte = (texte or "").strip().replace(",", ".")
    return float(texte) if texte else None


def booleen(texte):
    texte = (texte or "").strip().lower()
    if texte in {"1", "true", "vrai", "oui"}:
        return True
    if texte in {"0", "false", "faux", "non"}:
        return False
    return None


def date_ou_none(texte):
    try:
        return date.fromisoformat((texte or "")[:10])
    except ValueError:
        return None


def regles_rge(G):
    return sorted(d["id"] for _, d in G.nodes(data=True) if d.get("type_regle") == "RGE")


# ---------------------------------------------------------------------------
# 1. Devis à 5,5 % sans preuve
# ---------------------------------------------------------------------------
def age_du_logement(chantier, annee_devis):
    """True si plus de 2 ans, False si 2 ans ou moins, None si on ne sait pas."""
    plus_2_ans = booleen(chantier.get("logement_plus_2_ans"))
    if plus_2_ans is not None:
        return plus_2_ans
    annee = nombre(chantier.get("annee_construction"))
    if annee is None:
        return None
    return annee_devis - int(annee) > 2


def tva_reduite_sans_preuve(G, dossier=DONNEES_SQL):
    chantiers = {c["id"]: c for c in lire(dossier, "chantiers")}
    lignes = {}
    for l in lire(dossier, "lignes_devis"):
        lignes.setdefault(l["devis_id"], []).append(l)
    rge = regles_rge(G)
    res = []
    for d in lire(dossier, "devis"):
        if nombre(d["taux_tva"]) != 5.5 or d["statut"] in STATUTS_IGNORES:
            continue
        jour = date_ou_none(d["date_creation"])
        annee = jour.year if jour else q.ANNEE_EN_COURS
        chantier = chantiers.get(d["chantier_id"], {})
        age = age_du_logement(chantier, annee)

        # Produits du devis qui n'ont pas droit au 5,5 % d'après le graphe
        refusees, non_prouvees = [], []
        for l in lignes.get(d["id"], []):
            ref = l.get("produit_ref")
            if not ref or nombre(l.get("taux_tva")) != 5.5:
                continue
            try:
                annee_constr = nombre(chantier.get("annee_construction"))
                tva = q.quelle_tva(G, ref, int(annee_constr) if annee_constr else None,
                                   logement_plus_2_ans=age, annee=annee)
            except KeyError:
                continue
            if tva["taux"] == 5.5:
                continue
            if any("absent des données" in t for t in tva["points_a_verifier"]):
                non_prouvees.append(ref)  # Uw inconnu : peut-être permis, à prouver
            else:
                refusees.append((ref, tva["regle"]))

        if age is False:
            niveau, motif = "urgent", "le logement a 2 ans ou moins : le 5,5 % n'est pas permis"
        elif refusees:
            niveau = "urgent"
            motif = "produit sans droit au 5,5 % : " + ", ".join(
                f"{ref} (règle {regle})" for ref, regle in refusees)
        elif age is None or non_prouvees:
            manques = []
            if age is None:
                manques.append("aucune preuve que le logement a plus de 2 ans "
                               "(année de construction et attestation à demander)")
            if non_prouvees:
                manques.append("performance thermique inconnue pour "
                               + ", ".join(non_prouvees) + " (fiche technique à demander)")
            niveau, motif = "attention", " ; ".join(manques)
        else:
            continue
        sources = rge + [r for _, r in refusees if r not in rge]
        res.append({
            "id": f"ALR-TVA-{d['id']}",
            "type": "tva_reduite_sans_preuve",
            "niveau": niveau,
            "message": f"Devis {d['id']} à 5,5 % : {motif}.",
            "cible": {"type": "devis", "id": d["id"]},
            "date_echeance": None,
            "sources": sources,
        })
    return res


# ---------------------------------------------------------------------------
# 2. Accord fournisseur oublié sur une ligne de devis
# ---------------------------------------------------------------------------
def accord_oublie(G, dossier=DONNEES_SQL):
    devis = {d["id"]: d for d in lire(dossier, "devis")}
    res = []
    for l in lire(dossier, "lignes_devis"):
        ref = l.get("produit_ref")
        if not ref or (l.get("accord_id") or "").strip():
            continue
        d = devis.get(l["devis_id"], {})
        if d.get("statut") in STATUTS_IGNORES:
            continue
        jour = date_ou_none(d.get("date_creation")) or date.today()
        try:
            s = q.accord_du_produit(G, ref, jour)
        except KeyError:
            continue
        if s["statut"] not in {"actif", "expire bientôt"}:
            continue
        res.append({
            "id": f"ALR-AO-{l['devis_id']}-{l['id']}",
            "type": "accord_oublie",
            "niveau": "attention",
            "message": (f"Devis {l['devis_id']} : {ref} vient d'un fournisseur sous accord "
                        f"{s['accord_id']} ({s['remise_pct']} % de remise sur le prix d'achat), "
                        "mais la ligne n'indique pas l'accord."),
            "cible": {"type": "devis", "id": l["devis_id"]},
            "date_echeance": s["date_fin"],
            "sources": [s["accord_id"]],
        })
    return res


# ---------------------------------------------------------------------------
# 3. Pose trop longue
# ---------------------------------------------------------------------------
def pose_depassee(G, dossier=DONNEES_SQL):
    alias = {a["alias"].strip().lower(): a["produit_ref"] for a in lire(dossier, "produits_alias")}
    noms = {d["nom"].strip().lower(): d["ref"] for _, d in G.nodes(data=True)
            if d["type"] == "Produit"}
    res = []
    for p in lire(dossier, "poses"):
        prevues, reelles = nombre(p["heures_prevues"]), nombre(p["heures_reelles"])
        if not prevues or reelles is None:
            continue
        ecart = (reelles - prevues) / prevues
        if ecart <= SEUIL_POSE_ATTENTION:
            continue
        ouvrage = (p.get("ouvrage") or "").strip()
        ref = alias.get(ouvrage.lower()) or noms.get(ouvrage.lower())
        note = (p.get("note") or "").strip()
        message = (f"Pose {ouvrage or 'sans ouvrage'} chez {p['client_id'] or p['client_source']} "
                   f"(semaine {p['semaine']}, {p['jour']}) : {reelles:g} h au lieu de "
                   f"{prevues:g} h (+{round(ecart * 100)} %).")
        if note:
            message += f" Note : {note}."
        res.append({
            "id": f"ALR-POSE-{p['id']}",
            "type": "pose_depassee",
            "niveau": "urgent" if ecart >= SEUIL_POSE_URGENT else "attention",
            "message": message,
            "cible": {"type": "client", "id": p["client_id"]} if p["client_id"]
                     else {"type": "pose", "id": p["id"]},
            "date_echeance": None,
            "sources": [ref] if ref else [],
        })
    return res


def toutes(G, dossier=DONNEES_SQL):
    return tva_reduite_sans_preuve(G, dossier) + accord_oublie(G, dossier) + pose_depassee(G, dossier)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from construire_graphe import construire_graphe
    G = construire_graphe()
    for nom, f in [("TVA 5,5 % sans preuve", tva_reduite_sans_preuve),
                   ("Accord oublié", accord_oublie), ("Pose trop longue", pose_depassee)]:
        alertes = f(G)
        print(f"{nom} : {len(alertes)} alerte(s)")
        for a in alertes[:3]:
            print("  -", a["niveau"], a["message"])
