"""
Les questions qu'on pose au graphe.

Chaque réponse donne aussi son CHEMIN dans le graphe et sa SOURCE :
c'est ce qui permet au copilote de dire "voici la réponse, et voici d'où elle vient".

Les identifiants sont ceux du contrat (docs/contrats.md) : réf produit
(KL-BAIE-ALU-02), id fournisseur (KLINE), id accord (ACC-KLINE), id règle.
"""

from datetime import date

ANNEE_EN_COURS = 2026


# ---------------------------------------------------------------------------
# Petits outils pour suivre les flèches
# ---------------------------------------------------------------------------
def voisins(G, noeud, type_lien):
    """Les nœuds au bout des flèches de ce type qui partent de `noeud`."""
    return [b for _, b, d in G.out_edges(noeud, data=True) if d["type"] == type_lien]


def precedents(G, noeud, type_lien):
    """Les nœuds d'où partent les flèches de ce type qui arrivent sur `noeud`."""
    return [a for a, _, d in G.in_edges(noeud, data=True) if d["type"] == type_lien]


def produit(G, ref):
    cle = f"produit:{ref}"
    if cle not in G:
        raise KeyError(f"Produit inconnu : {ref}")
    return cle


def fournisseur_du_produit(G, ref):
    """Le nœud Fournisseur qui FOURNIT ce produit."""
    return precedents(G, produit(G, ref), "FOURNIT")[0]


def taux_de_la_regle(G, regle):
    return G.nodes[voisins(G, regle, "DONNE_TAUX")[0]]["taux"]


def respecte_seuil(valeur, comparaison, seuil):
    if valeur is None:
        return False
    return valeur <= seuil if comparaison == "<=" else valeur > seuil


# ---------------------------------------------------------------------------
# Question 1 : trouver un produit à partir de mots ("baie alu", "fenetre pvc")
#   Les produits du référentiel passent en premier : les nouveaux pré-devis
#   utilisent le référentiel (contrat §5). catalogue="bruno" ou "referentiel"
#   pour ne chercher que dans l'un des deux.
# ---------------------------------------------------------------------------
def chercher_produits(G, *mots, catalogue=None):
    mots = [m.lower() for m in mots]
    trouves = []
    for n, d in G.nodes(data=True):
        if d["type"] != "Produit":
            continue
        if catalogue and d["catalogue"] != catalogue:
            continue
        texte = f"{d['ref']} {d['nom']} {d['categorie'] or ''}".lower()
        if all(m in texte for m in mots):
            trouves.append((d["catalogue"] != "referentiel", d["ref"]))
    return [ref for _, ref in sorted(trouves)]


def equivalent_referentiel(G, ref):
    """Pour un produit de Bruno : son équivalent évident dans le référentiel, ou None."""
    equivalents = voisins(G, produit(G, ref), "EQUIVALENT_A")
    return G.nodes[equivalents[0]]["ref"] if equivalents else None


# ---------------------------------------------------------------------------
# Question 2 : quelle TVA pour tel produit dans tel logement ?
# ---------------------------------------------------------------------------
def quelle_tva(G, ref, annee_construction, usage="habitation", annee=ANNEE_EN_COURS):
    p = produit(G, ref)
    pd = G.nodes[p]
    cat = voisins(G, p, "EST_UN")[0]
    age = annee - annee_construction

    def reponse(regle, raison, chemin, points_a_verifier=()):
        r = G.nodes[regle]
        return {
            "produit": ref,
            "taux": taux_de_la_regle(G, regle),
            "regle": r["id"],
            "raison": raison,
            "mention_obligatoire": r["mention_obligatoire"],
            "source": r["source"],
            "chemin": chemin,
            "points_a_verifier": list(points_a_verifier),
        }

    neuf = "regle:TVA-NEUF-AGENC-06"

    # Cas A : agencement (dressing, bibliothèque) -> toujours 20 %
    if neuf in voisins(G, cat, "SOUMISE_A"):
        return reponse(neuf, "Agencement mobilier sur mesure : taux normal.", [p, cat, neuf])

    # Cas B : logement de 2 ans ou moins, ou local professionnel -> 20 %
    #   (l'âge minimum vient de la règle RGE / rénovation : age_min_logement)
    sinon = voisins(G, cat, "SINON")[0]
    age_min = G.nodes[sinon]["age_min_logement"]
    if age <= age_min or usage != "habitation":
        raison = (f"Logement de {age} an(s), pas plus de {age_min} ans." if age <= age_min
                  else "Local professionnel, pas un logement.")
        return reponse(neuf, raison, [p, neuf])

    # Cas C : produit performant -> règle RGE -> 5,5 %
    rate = ""
    a_verifier = []
    for regle in voisins(G, cat, "PEUT_BENEFICIER_DE"):
        r = G.nodes[regle]
        v = pd["coef_thermique"]
        if v is None:
            rate = f"{r['grandeur']} du produit inconnu ({r['id']} non vérifiable)."
            a_verifier.append(
                f"{ref} : {r['grandeur']} absent des données, la TVA à 5,5 % ({r['id']}) "
                "est peut-être possible si Bruno fournit la fiche technique.")
            continue
        if respecte_seuil(v, r["comparaison"], r["seuil_valeur"]):
            raison = (f"{r['grandeur']} {v:g} {r['comparaison']} {r['seuil_valeur']:g}, "
                      f"logement de {annee_construction} ({age} ans).")
            return reponse(regle, raison, [p, cat, regle])
        rate = (f"{r['grandeur']} {v:g} ne respecte pas "
                f"{r['comparaison']} {r['seuil_valeur']:g} ({r['id']}).")

    # Cas D : rénovation sans critère RGE -> 10 %
    return reponse(sinon, f"Rénovation d'un logement de {age} ans. {rate}".strip(),
                   [p, cat, sinon], a_verifier)


# ---------------------------------------------------------------------------
# Question 3 : l'accord avec ce fournisseur est-il actif ? expire-t-il bientôt ?
#   fournisseur_id : l'id du contrat (KLINE, DECEUNINCK…)
# ---------------------------------------------------------------------------
def statut_accord(G, fournisseur_id, aujourd_hui=None, prevenir_jours=30):
    aujourd_hui = aujourd_hui or date.today()
    f = f"fournisseur:{fournisseur_id}"
    accords = voisins(G, f, "ACCORDE") if f in G else []
    if not accords:
        return {"fournisseur_id": fournisseur_id, "accord_id": None,
                "statut": "aucun accord", "remise_pct": 0}
    a = G.nodes[accords[0]]
    fin = date.fromisoformat(a["date_fin"])
    jours = (fin - aujourd_hui).days
    if not a["actif"] or jours < 0:
        statut, remise = "expiré", 0
    elif jours <= prevenir_jours:
        statut, remise = "expire bientôt", a["remise_pct"]
    else:
        statut, remise = "actif", a["remise_pct"]
    return {"fournisseur_id": fournisseur_id, "accord_id": a["id"], "statut": statut,
            "remise_pct": remise, "date_fin": a["date_fin"], "jours_restants": jours}


def accord_du_produit(G, ref, aujourd_hui=None):
    fournisseur_id = G.nodes[fournisseur_du_produit(G, ref)]["id"]
    return statut_accord(G, fournisseur_id, aujourd_hui)


# ---------------------------------------------------------------------------
# Question 4 : quelles majorations de pose pour ce chantier ?
#   conditions possibles (colonnes de la table SQL chantiers) :
#   "depose_totale", "etage_sans_ascenseur", "hyper_centre_abf"
# ---------------------------------------------------------------------------
def majorations(G, conditions):
    res = []
    for n, d in G.nodes(data=True):
        if d.get("type_regle") == "MAJORATION" and d["declencheur"] in conditions:
            res.append({"regle": d["id"], "pct": d["majoration_pct"],
                        "mention_obligatoire": d["mention_obligatoire"]})
    return res


# ---------------------------------------------------------------------------
# Question 5 : une ligne de pré-devis (prix HT, TVA, sources)
#   Pour un produit de Bruno, le temps de pose et le taux horaire ne sont pas
#   connus : la pose n'est pas chiffrée et c'est dit dans points_a_verifier.
# ---------------------------------------------------------------------------
def ligne_pre_devis(G, ref, quantite, annee_construction, conditions=(),
                    usage="habitation", aujourd_hui=None):
    pd = G.nodes[produit(G, ref)]
    tva = quelle_tva(G, ref, annee_construction, usage)
    majs = majorations(G, conditions)
    a_verifier = list(tva["points_a_verifier"])
    coef_pose = 1 + sum(m["pct"] for m in majs) / 100
    fourniture = pd["prix_vente_ht"] * quantite
    if pd["temps_pose_h"] is None or pd["taux_horaire_pose_ht"] is None:
        heures, pose = None, 0.0
        a_verifier.append(f"{ref} : temps de pose inconnu, pose non chiffrée.")
    else:
        heures = round(pd["temps_pose_h"] * coef_pose, 2)
        pose = pd["temps_pose_h"] * coef_pose * pd["taux_horaire_pose_ht"] * quantite
    total_ht = round(fourniture + pose, 2)
    return {
        "produit": ref,
        "nom": pd["nom"],
        "catalogue": pd["catalogue"],
        "quantite": quantite,
        "fourniture_ht": round(fourniture, 2),
        "heures_pose_unitaire": heures,
        "pose_ht": round(pose, 2),
        "total_ht": total_ht,
        "tva": tva,
        "total_ttc": round(total_ht * (1 + tva["taux"] / 100), 2),
        "majorations": majs,
        "accord": accord_du_produit(G, ref, aujourd_hui),
        "sources": [s for s in [pd["source"], tva["regle"]] if s] + [m["regle"] for m in majs],
        "points_a_verifier": a_verifier,
    }


# ---------------------------------------------------------------------------
# Question 6 : les alertes du jour (pour l'écran "Alertes" du copilote)
#   Seulement les fournisseurs qui ont un accord : expiré, inactif ou qui
#   expire bientôt (contrat §4 : accord_expire et hors_accord).
# ---------------------------------------------------------------------------
def alertes(G, aujourd_hui=None, prevenir_jours=30):
    aujourd_hui = aujourd_hui or date.today()
    res = []
    for n, d in G.nodes(data=True):
        if d["type"] != "Fournisseur" or not voisins(G, n, "ACCORDE"):
            continue
        s = statut_accord(G, d["id"], aujourd_hui, prevenir_jours)
        if s["statut"] == "actif":
            continue
        produits = sorted(G.nodes[p]["ref"] for p in voisins(G, n, "FOURNIT"))
        if s["statut"] == "expiré":
            msg = f"Accord {s['accord_id']} avec {d['nom']} expiré le {s['date_fin']} : pas de remise."
        else:
            msg = (f"Accord {s['accord_id']} avec {d['nom']} expire dans "
                   f"{s['jours_restants']} jours ({s['date_fin']}).")
        res.append({"fournisseur_id": d["id"], "fournisseur": d["nom"],
                    "accord_id": s["accord_id"], "statut": s["statut"],
                    "date_fin": s["date_fin"], "message": msg,
                    "produits_concernes": produits})
    return res
