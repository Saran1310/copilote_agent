"""
Les questions qu'on pose au graphe.

Chaque réponse donne aussi son CHEMIN dans le graphe et sa SOURCE :
c'est ce qui permet au copilote de dire "voici la réponse, et voici d'où elle vient".
"""

from datetime import date

ANNEE_EN_COURS = 2026


# ---------------------------------------------------------------------------
# Petits outils pour suivre les flèches
# ---------------------------------------------------------------------------
def voisins(G, noeud, type_lien):
    """Les nœuds au bout des flèches de ce type qui partent de `noeud`."""
    return [b for _, b, d in G.out_edges(noeud, data=True) if d["type"] == type_lien]


def produit(G, ref):
    cle = f"produit:{ref}"
    if cle not in G:
        raise KeyError(f"Produit inconnu : {ref}")
    return cle


def taux_de_la_regle(G, regle):
    return G.nodes[voisins(G, regle, "DONNE_TAUX")[0]]["taux"]


def respecte_seuil(valeur, comparaison, seuil):
    if valeur is None:
        return False
    return valeur <= seuil if comparaison == "<=" else valeur > seuil


# ---------------------------------------------------------------------------
# Question 1 : trouver un produit à partir de mots ("baie alu", "fenetre pvc")
# ---------------------------------------------------------------------------
def chercher_produits(G, *mots):
    mots = [m.lower() for m in mots]
    trouves = []
    for n, d in G.nodes(data=True):
        if d["type"] != "Produit":
            continue
        cat = G.nodes[voisins(G, n, "EST_UN")[0]]["label"]
        texte = f"{d['ref']} {d['designation']} {cat}".lower()
        if all(m in texte for m in mots):
            trouves.append(d["ref"])
    return trouves


# ---------------------------------------------------------------------------
# Question 2 : quelle TVA pour tel produit dans tel logement ?
# ---------------------------------------------------------------------------
def quelle_tva(G, ref, annee_construction, usage="habitation", annee=ANNEE_EN_COURS):
    p = produit(G, ref)
    pd = G.nodes[p]
    cat = voisins(G, p, "EST_UN")[0]
    age = annee - annee_construction

    def reponse(regle, raison, chemin):
        r = G.nodes[regle]
        return {
            "produit": ref,
            "taux": taux_de_la_regle(G, regle),
            "regle": r["code"],
            "raison": raison,
            "mention_devis": r["mention_devis"],
            "source": r["source"],
            "chemin": chemin,
        }

    neuf = "regle:TVA-NEUF-AGENC-06"

    # Cas A : agencement (dressing, bibliothèque) -> toujours 20 %
    if neuf in voisins(G, cat, "SOUMISE_A"):
        return reponse(neuf, "Agencement mobilier sur mesure : taux normal.", [p, cat, neuf])

    # Cas B : logement de moins de 2 ans, ou local professionnel -> 20 %
    if age <= 2 or usage != "habitation":
        raison = (f"Logement de {age} an(s), pas plus de 2 ans." if age <= 2
                  else "Local professionnel, pas un logement.")
        return reponse(neuf, raison, [p, neuf])

    # Cas C : produit performant -> règle RGE -> 5,5 %
    rate = ""
    for regle in voisins(G, cat, "PEUT_BENEFICIER_DE"):
        r = G.nodes[regle]
        v = pd["performance"]
        if respecte_seuil(v, r["comparaison"], r["seuil"]):
            raison = (f"{r['grandeur']} {v:g} {r['comparaison']} {r['seuil']:g}, "
                      f"logement de {annee_construction} ({age} ans).")
            return reponse(regle, raison, [p, cat, regle])
        rate = f"{r['grandeur']} {v} ne respecte pas {r['comparaison']} {r['seuil']:g} ({r['code']})."

    # Cas D : rénovation sans critère RGE -> 10 %
    sinon = voisins(G, cat, "SINON")[0]
    return reponse(sinon, f"Rénovation d'un logement de {age} ans. {rate}", [p, cat, sinon])


# ---------------------------------------------------------------------------
# Question 3 : l'accord avec ce fournisseur est-il actif ? expire-t-il bientôt ?
# ---------------------------------------------------------------------------
def statut_accord(G, fournisseur, aujourd_hui=None, prevenir_jours=30):
    aujourd_hui = aujourd_hui or date.today()
    f = f"fournisseur:{fournisseur}"
    accords = voisins(G, f, "A_UN_ACCORD") if f in G else []
    if not accords:
        return {"fournisseur": fournisseur, "statut": "aucun accord", "remise_pct": 0}
    a = G.nodes[accords[0]]
    fin = date.fromisoformat(a["date_fin"])
    jours = (fin - aujourd_hui).days
    if not a["actif"] or jours < 0:
        statut, remise = "expiré", 0
    elif jours <= prevenir_jours:
        statut, remise = "expire bientôt", a["remise_pct"]
    else:
        statut, remise = "actif", a["remise_pct"]
    return {"fournisseur": fournisseur, "statut": statut, "remise_pct": remise,
            "date_fin": a["date_fin"], "jours_restants": jours}


def accord_du_produit(G, ref, aujourd_hui=None):
    fournisseur = G.nodes[voisins(G, produit(G, ref), "FOURNI_PAR")[0]]["label"]
    return statut_accord(G, fournisseur, aujourd_hui)


# ---------------------------------------------------------------------------
# Question 4 : quelles majorations de pose pour ce chantier ?
#   conditions possibles : "depose_totale", "etage_sans_ascenseur", "hyper_centre"
# ---------------------------------------------------------------------------
def majorations(G, conditions):
    res = []
    for n, d in G.nodes(data=True):
        if d.get("sorte") == "majoration" and d["declencheur"] in conditions:
            res.append({"regle": d["code"], "pct": d["majoration_pose_pct"],
                        "mention_devis": d["mention_devis"]})
    return res


# ---------------------------------------------------------------------------
# Question 5 : une ligne de pré-devis (prix HT, TVA, sources)
# ---------------------------------------------------------------------------
def ligne_pre_devis(G, ref, quantite, annee_construction, conditions=(),
                    usage="habitation", aujourd_hui=None):
    pd = G.nodes[produit(G, ref)]
    tva = quelle_tva(G, ref, annee_construction, usage)
    majs = majorations(G, conditions)
    coef_pose = 1 + sum(m["pct"] for m in majs) / 100
    heures = pd["temps_pose_h"] * coef_pose
    fourniture = pd["prix_vente_ht"] * quantite
    pose = heures * pd["taux_horaire_ht"] * quantite
    total_ht = round(fourniture + pose, 2)
    return {
        "produit": ref,
        "designation": pd["designation"],
        "quantite": quantite,
        "fourniture_ht": round(fourniture, 2),
        "heures_pose_unitaire": round(heures, 2),
        "pose_ht": round(pose, 2),
        "total_ht": total_ht,
        "tva": tva,
        "total_ttc": round(total_ht * (1 + tva["taux"] / 100), 2),
        "majorations": majs,
        "accord": accord_du_produit(G, ref, aujourd_hui),
        "sources": [pd["source"], tva["regle"]] + [m["regle"] for m in majs],
    }


# ---------------------------------------------------------------------------
# Question 6 : les alertes du jour (pour l'écran "Alertes" du copilote)
# ---------------------------------------------------------------------------
def alertes(G, aujourd_hui=None, prevenir_jours=30):
    aujourd_hui = aujourd_hui or date.today()
    res = []
    for n, d in G.nodes(data=True):
        if d["type"] != "Fournisseur" or d["label"].startswith("Atelier Michel"):
            continue  # la fabrication maison n'a pas besoin d'accord
        s = statut_accord(G, d["label"], aujourd_hui, prevenir_jours)
        if s["statut"] == "actif":
            continue
        produits = sorted(G.nodes[a]["ref"] for a, _, l in G.in_edges(n, data=True)
                          if l["type"] == "FOURNI_PAR")
        if s["statut"] == "expiré":
            msg = f"Accord {d['label']} expiré le {s['date_fin']} : pas de remise."
        elif s["statut"] == "expire bientôt":
            msg = f"Accord {d['label']} expire dans {s['jours_restants']} jours ({s['date_fin']})."
        else:
            msg = f"{d['label']} : aucun accord fournisseur enregistré."
        res.append({"fournisseur": d["label"], "statut": s["statut"],
                    "message": msg, "produits_concernes": produits})
    return res
