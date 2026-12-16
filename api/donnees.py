"""Accès aux vraies données (ticket #51).

- Devis, clients, chantiers : base SQL produite par le pipeline de P1
  (`python -m src.ingest.run_all` -> data/clean/ateliers_michel.db).
- Accords, fournisseurs, produits : CSV du graphe préparés par P1
  (data/clean/graphe/), en attendant que le graphe de P2 soit fusionné.

Chaque fonction rend un dict au format du contrat (section 4). Les montants
sont des Decimal : les schémas les sérialisent en chaînes ("7920.00").
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from api import config
from api.erreurs import ErreurAPI

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_GRAPHE = RACINE / "data" / "clean" / "graphe"

# Seuils des alertes (contrat §4, GET /api/alertes)
JOURS_ACCORD_ATTENTION = 30
JOURS_ACCORD_URGENT = 7
JOURS_SANS_REPONSE = 15
NB_DERNIERS_DEVIS = 5

STATUTS = ["brouillon", "a_valider", "envoye", "signe", "refuse", "inconnu"]
ORDRE_NIVEAUX = {"urgent": 0, "attention": 1, "info": 2}


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------

def aujourd_hui() -> date:
    """Date du jour à l'heure de Paris (le serveur Render est en UTC)."""
    return datetime.now(ZoneInfo("Europe/Paris")).date()


def chemin_base() -> Path:
    return Path(config.DB_PATH) if config.DB_PATH else RACINE / "data" / "clean" / "ateliers_michel.db"


def connexion() -> sqlite3.Connection:
    """Connexion en lecture seule ; 503 si la base n'a pas été générée."""
    chemin = chemin_base()
    if not chemin.exists():
        raise ErreurAPI(503, "BASE_INDISPONIBLE",
                        "La base n'est pas générée : lancer `python -m src.ingest.run_all`.")
    con = sqlite3.connect(f"file:{chemin.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def base_disponible() -> bool:
    try:
        with connexion() as con:
            con.execute("SELECT 1 FROM devis LIMIT 1")
        return True
    except (ErreurAPI, sqlite3.Error):
        return False


def montant(valeur) -> Decimal | None:
    """Nombre de la base -> Decimal à 2 décimales (None reste None)."""
    if valeur is None:
        return None
    return Decimal(str(valeur)).quantize(Decimal("0.01"))


def decimal_ou_none(valeur) -> Decimal | None:
    return None if valeur is None else Decimal(str(valeur))


def booleen(valeur) -> bool | None:
    return None if valeur is None else bool(valeur)


def lire_csv(nom: str) -> list[dict]:
    with open(DOSSIER_GRAPHE / nom, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def date_fr(d: date) -> str:
    return d.strftime("%d/%m/%Y")


# Nom du client : celui de la table clients, sinon le nom écrit dans le suivi.
SELECT_DEVIS = """
    SELECT d.*, COALESCE(c.nom, d.client_source) AS client_nom, c.id AS client_id
    FROM devis d
    LEFT JOIN chantiers ch ON ch.id = d.chantier_id
    LEFT JOIN clients c    ON c.id = ch.client_id
"""


def resume(ligne: sqlite3.Row) -> dict:
    return {
        "id": ligne["id"],
        "client": ligne["client_nom"],
        "statut": ligne["statut"],
        "total_ht": montant(ligne["total_ht"]),
        "date_envoi": ligne["date_envoi"],
    }


# ---------------------------------------------------------------------------
# GET /api/tableau-de-bord
# ---------------------------------------------------------------------------

def tableau_de_bord(annee: int | None = None) -> dict:
    """Mêmes définitions que la vue v_tableau_de_bord de P1, avec un filtre par année."""
    annee = annee or aujourd_hui().year
    filtre = "substr(date_creation, 1, 4) = ?"
    with connexion() as con:
        effectifs = dict(con.execute(
            f"SELECT statut, COUNT(*) FROM devis WHERE {filtre} GROUP BY statut", (str(annee),)
        ).fetchall())
        ca = con.execute(
            f"""SELECT COALESCE(SUM(CASE WHEN statut = 'signe'  THEN total_ht END), 0),
                       COALESCE(SUM(CASE WHEN statut = 'envoye' THEN total_ht END), 0)
                FROM devis WHERE {filtre}""", (str(annee),)
        ).fetchone()
        derniers = con.execute(
            f"{SELECT_DEVIS} WHERE substr(d.date_creation, 1, 4) = ? "
            "ORDER BY d.date_creation DESC, d.id DESC LIMIT ?", (str(annee), NB_DERNIERS_DEVIS)
        ).fetchall()

    par_statut = {s: effectifs.get(s, 0) for s in STATUTS}
    decides = par_statut["signe"] + par_statut["refuse"]
    taux = (Decimal(par_statut["signe"]) / Decimal(decides)).quantize(Decimal("0.01")) if decides else None
    return {
        "periode": str(annee),
        "nb_devis": sum(par_statut.values()),
        "par_statut": par_statut,
        "taux_signature": taux,
        "ca_signe_ht": montant(ca[0]),
        "ca_prevu_ht": montant(ca[1]),
        "derniers_devis": [resume(d) for d in derniers],
    }


# ---------------------------------------------------------------------------
# GET /api/devis et GET /api/devis/{id}
# ---------------------------------------------------------------------------

def lister_devis(statut: str | None = None) -> list[dict]:
    requete, params = SELECT_DEVIS, ()
    if statut:
        requete, params = requete + " WHERE d.statut = ?", (statut,)
    with connexion() as con:
        lignes = con.execute(requete + " ORDER BY d.date_creation DESC, d.id DESC", params).fetchall()
    return [resume(d) for d in lignes]


def detail_devis(devis_id: str) -> dict:
    with connexion() as con:
        d = con.execute(f"{SELECT_DEVIS} WHERE d.id = ?", (devis_id,)).fetchone()
        if d is None:
            raise ErreurAPI(404, "DEVIS_INTROUVABLE", f"Le devis {devis_id} n'existe pas.")
        ch = con.execute("SELECT * FROM chantiers WHERE id = ?", (d["chantier_id"],)).fetchone()
        lignes = con.execute("SELECT * FROM lignes_devis WHERE devis_id = ? ORDER BY id", (devis_id,)).fetchall()
        anomalies = con.execute(
            "SELECT champ, probleme FROM anomalies "
            "WHERE table_cible = 'devis' AND id_cible = ? AND action = 'a_verifier' ORDER BY id",
            (devis_id,),
        ).fetchall()

    points = []
    if not lignes:
        points.append("Devis repris du suivi de Bruno : seul le total est connu, pas le détail des lignes.")
    if d["taux_tva"] is None:
        points.append("Taux de TVA absent ou illisible dans le suivi : à confirmer.")
    points += [f"{a['champ']} : {a['probleme']}" for a in anomalies]

    return {
        "id": d["id"],
        "statut": d["statut"],
        "client": {"id": d["client_id"] or "", "nom": d["client_nom"]},
        "chantier": {
            "id": d["chantier_id"],
            "ville": ch["ville"] if ch else None,
            "annee_construction": ch["annee_construction"] if ch else None,
            "logement_plus_2_ans": booleen(ch["logement_plus_2_ans"]) if ch else None,
            "depose_totale": booleen(ch["depose_totale"]) if ch else None,
        },
        "lignes": [
            {
                "id": l["id"],
                "type_ligne": l["type_ligne"],
                "produit_ref": l["produit_ref"],
                "designation": l["designation"],
                "quantite": decimal_ou_none(l["quantite"]),
                "unite": l["unite"],
                "prix_unitaire_ht": montant(l["prix_unitaire_ht"]),
                "remise_pct": montant(l["remise_pct"] or 0),
                "accord_id": l["accord_id"],
                "taux_tva": decimal_ou_none(l["taux_tva"]),
                "total_ht": montant(l["total_ht"]),
            }
            for l in lignes
        ],
        "totaux": {
            "total_ht": montant(d["total_ht"]),
            "total_tva": montant(d["total_tva"]),
            "total_ttc": montant(d["total_ttc"]),
        },
        # Les devis du suivi ne disent pas quelles règles ont été appliquées.
        "regles_appliquees": [],
        "mentions_obligatoires": [],
        "points_a_verifier": points,
        "duree_ms": None,
    }


# ---------------------------------------------------------------------------
# GET /api/alertes
# ---------------------------------------------------------------------------

def alertes(jour: date | None = None) -> list[dict]:
    jour = jour or aujourd_hui()
    resultat = alertes_accords(jour) + alertes_devis_sans_reponse(jour)
    return sorted(resultat, key=lambda a: ORDRE_NIVEAUX[a["niveau"]])


def alertes_accords(jour: date) -> list[dict]:
    noms = {f["id"]: f["nom"] for f in lire_csv("fournisseurs.csv")}
    produits = lire_csv("produits.csv")
    res = []
    for acc in lire_csv("accords.csv"):
        fin = date.fromisoformat(acc["date_fin"])
        fournisseur = noms.get(acc["fournisseur_id"], acc["fournisseur_id"])
        jours = (fin - jour).days
        actif = acc["actif"].strip().lower() == "true" and jours >= 0

        if actif and jours <= JOURS_ACCORD_ATTENTION:
            res.append({
                "id": f"ALR-{acc['id']}",
                "type": "accord_expire",
                "niveau": "urgent" if jours <= JOURS_ACCORD_URGENT else "attention",
                "message": f"L'accord {acc['id']} avec {fournisseur} expire le {date_fr(fin)}"
                           f" (dans {jours} jour{'s' if jours > 1 else ''}).",
                "cible": {"type": "accord", "id": acc["id"]},
                "date_echeance": fin,
            })
        elif not actif:
            # Accord inactif ou expiré : chaque produit de ce fournisseur est « hors accord ».
            for p in produits:
                if p["fournisseur_id"] != acc["fournisseur_id"]:
                    continue
                res.append({
                    "id": f"ALR-HA-{p['ref']}",
                    "type": "hors_accord",
                    "niveau": "attention",
                    "message": f"Le produit {p['ref']} vient de {fournisseur}, "
                               f"dont l'accord a expiré le {date_fr(fin)}.",
                    "cible": {"type": "accord", "id": acc["id"]},
                    "date_echeance": fin,
                })
    return res


def alertes_devis_sans_reponse(jour: date) -> list[dict]:
    limite = jour - timedelta(days=JOURS_SANS_REPONSE)
    with connexion() as con:
        lignes = con.execute(
            "SELECT id, date_envoi FROM devis "
            "WHERE statut = 'envoye' AND date_reponse IS NULL AND date_envoi <= ? "
            "ORDER BY date_envoi",
            (limite.isoformat(),),
        ).fetchall()
    res = []
    for d in lignes:
        jours = (jour - date.fromisoformat(d["date_envoi"])).days
        res.append({
            "id": f"ALR-{d['id']}",
            "type": "devis_sans_reponse",
            "niveau": "info",
            "message": f"Devis {d['id']} envoyé il y a {jours} jours sans réponse.",
            "cible": {"type": "devis", "id": d["id"]},
            "date_echeance": None,
            "date_envoi": d["date_envoi"],
        })
    return res
