"""Accès aux vraies données (ticket #51).

- Devis, clients, chantiers : base SQL produite par le pipeline de P1
  (`python -m src.ingest.run_all` -> data/clean/ateliers_michel.db).
- Accords, fournisseurs, produits : CSV du graphe préparés par P1
  (data/clean/graphe/), en attendant que le graphe de P2 soit fusionné.
- Pré-devis du copilote (ticket #52) : écrits dans les tables devis, lignes_devis,
  chantiers et clients de P1, plus une table `devis_ia` propre à l'API pour ce que
  le schéma SQL ne prévoit pas (règles, mentions, points à vérifier, durées).
- Validation par Bruno (ticket #52) : quantités corrigées, lignes et totaux
  recalculés comme le fait l'agent de P3, puis statut envoye ou refuse.

Chaque fonction rend un dict au format du contrat (section 4). Les montants
sont des Decimal : les schémas les sérialisent en chaînes ("7920.00").
"""

from __future__ import annotations

import csv
import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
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


def connexion_ecriture() -> sqlite3.Connection:
    """Connexion en écriture (pré-devis, validation) ; crée la table devis_ia si besoin."""
    chemin = chemin_base()
    if not chemin.exists():
        raise ErreurAPI(503, "BASE_INDISPONIBLE",
                        "La base n'est pas générée : lancer `python -m src.ingest.run_all`.")
    con = sqlite3.connect(chemin)
    con.row_factory = sqlite3.Row
    con.execute(TABLE_DEVIS_IA)
    return con


# Ce que le schéma de P1 ne prévoit pas pour un devis produit par le copilote.
TABLE_DEVIS_IA = """
    CREATE TABLE IF NOT EXISTS devis_ia (
        devis_id              TEXT PRIMARY KEY REFERENCES devis (id),
        notes                 TEXT,     -- notes de chantier envoyées par Bruno
        regles_appliquees     TEXT,     -- JSON
        mentions_obligatoires TEXT,     -- JSON
        points_a_verifier     TEXT,     -- JSON
        duree_ms              INTEGER,  -- temps de préparation par le copilote
        duree_validation_ms   INTEGER,  -- temps de relecture de Bruno
        date_validation       TEXT
    )
"""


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
        ia = contenu_ia(con, devis_id)

    if ia:
        return devis_du_copilote(d, ch, lignes, ia)

    points = []
    if not lignes:
        points.append("Devis repris du suivi de Bruno : seul le total est connu, pas le détail des lignes.")
    if d["taux_tva"] is None:
        points.append("Taux de TVA absent ou illisible dans le suivi : à confirmer.")
    points += [f"{a['champ']} : {a['probleme']}" for a in anomalies]

    return {
        **entete_devis(d, ch),
        "lignes": [format_ligne(l) for l in lignes],
        "totaux": totaux_devis(d),
        # Les devis du suivi ne disent pas quelles règles ont été appliquées.
        "regles_appliquees": [],
        "mentions_obligatoires": [],
        "points_a_verifier": points,
        "duree_ms": None,
    }


def entete_devis(d: sqlite3.Row, ch: sqlite3.Row | None) -> dict:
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
    }


def totaux_devis(d: sqlite3.Row) -> dict:
    return {
        "total_ht": montant(d["total_ht"]),
        "total_tva": montant(d["total_tva"]),
        "total_ttc": montant(d["total_ttc"]),
    }


def format_ligne(l: sqlite3.Row) -> dict:
    return {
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


def contenu_ia(con: sqlite3.Connection, devis_id: str) -> sqlite3.Row | None:
    """La ligne devis_ia du devis, ou None (devis du suivi, ou table pas encore créée)."""
    existe = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'devis_ia'").fetchone()
    if not existe:
        return None
    return con.execute("SELECT * FROM devis_ia WHERE devis_id = ?", (devis_id,)).fetchone()


def devis_du_copilote(d, ch, lignes, ia) -> dict:
    return {
        **entete_devis(d, ch),
        "lignes": [format_ligne(l) for l in lignes],
        "totaux": totaux_devis(d),
        "regles_appliquees": json.loads(ia["regles_appliquees"] or "[]"),
        "mentions_obligatoires": json.loads(ia["mentions_obligatoires"] or "[]"),
        "points_a_verifier": json.loads(ia["points_a_verifier"] or "[]"),
        "duree_ms": ia["duree_ms"],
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
                "fournisseur": fournisseur,  # pour le brief ; hors contrat, non renvoyé par l'API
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
                    "fournisseur": fournisseur,
                    "produit_ref": p["ref"],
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


# ---------------------------------------------------------------------------
# POST /api/pre-devis : enregistrer le pré-devis du copilote (ticket #52)
# ---------------------------------------------------------------------------

def prochain_id(con: sqlite3.Connection, table: str, prefixe: str, largeur: int) -> str:
    """Numéro suivant : D2026-095 -> D2026-096. C'est l'API qui numérote, pas l'agent
    (qui lit des CSV figés et renverrait toujours le même numéro)."""
    numeros = [
        int(m.group(1))
        for (valeur,) in con.execute(f"SELECT id FROM {table} WHERE id LIKE ?", (prefixe + "%",))
        if (m := re.fullmatch(re.escape(prefixe) + r"(\d+)", valeur))
    ]
    return f"{prefixe}{(max(numeros, default=0) + 1):0{largeur}d}"


def valeur_sql(valeur):
    """Decimal -> texte pour SQLite (qui ne connaît pas Decimal) ; le reste tel quel."""
    return str(valeur) if isinstance(valeur, Decimal) else valeur


def resoudre_client(con: sqlite3.Connection, client: dict) -> str | None:
    """Le client de la base : par id si le nom concorde, sinon par nom, sinon on le crée."""
    nom = (client.get("nom") or "").strip()
    if client.get("id"):
        connu = con.execute("SELECT nom FROM clients WHERE id = ?", (client["id"],)).fetchone()
        if connu and (not nom or connu["nom"].lower() == nom.lower()):
            return client["id"]
    if not nom:
        return None
    meme_nom = con.execute("SELECT id FROM clients WHERE lower(nom) = lower(?)", (nom,)).fetchone()
    if meme_nom:
        return meme_nom["id"]
    nouvel_id = prochain_id(con, "clients", "CLI-", 3)
    con.execute("INSERT INTO clients (id, nom) VALUES (?, ?)", (nouvel_id, nom))
    return nouvel_id


def resoudre_chantier(con: sqlite3.Connection, chantier: dict, client_id: str | None, notes: str) -> str | None:
    """Le chantier de la base s'il existe et appartient à ce client, sinon un nouveau chantier."""
    if client_id is None:
        return None
    if chantier.get("id"):
        connu = con.execute("SELECT client_id FROM chantiers WHERE id = ?", (chantier["id"],)).fetchone()
        if connu and connu["client_id"] == client_id:
            return chantier["id"]
    nouvel_id = prochain_id(con, "chantiers", "CHA-", 3)
    con.execute(
        "INSERT INTO chantiers (id, client_id, ville, annee_construction, logement_plus_2_ans, "
        "depose_totale, notes_brutes, date_visite) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (nouvel_id, client_id, chantier.get("ville"), chantier.get("annee_construction"),
         chantier.get("logement_plus_2_ans"), chantier.get("depose_totale"), notes,
         aujourd_hui().isoformat()),
    )
    return nouvel_id


def enregistrer_pre_devis(devis: dict, notes: str) -> str:
    """Enregistre le pré-devis en `a_valider` et renvoie son numéro."""
    lignes = devis.get("lignes") or []
    totaux = devis.get("totaux") or {}
    taux = {str(l.get("taux_tva")) for l in lignes if l.get("taux_tva") is not None}
    duree_ms = devis.get("duree_ms")

    with connexion_ecriture() as con:  # une seule transaction : tout ou rien
        client_id = resoudre_client(con, devis.get("client") or {})
        chantier_id = resoudre_chantier(con, devis.get("chantier") or {}, client_id, notes)
        devis_id = prochain_id(con, "devis", f"D{aujourd_hui().year}-", 3)
        con.execute(
            "INSERT INTO devis (id, numero_origine, chantier_id, client_source, statut, date_creation, "
            "taux_tva, total_ht, total_tva, total_ttc, genere_par_ia, duree_preparation_min) "
            "VALUES (?, ?, ?, ?, 'a_valider', ?, ?, ?, ?, ?, 1, ?)",
            (devis_id, devis_id, chantier_id, (devis.get("client") or {}).get("nom"),
             aujourd_hui().isoformat(), taux.pop() if len(taux) == 1 else None,
             valeur_sql(totaux.get("total_ht")), valeur_sql(totaux.get("total_tva")),
             valeur_sql(totaux.get("total_ttc")),
             math.ceil(duree_ms / 60000) if duree_ms else None),
        )
        for l in lignes:
            con.execute(
                "INSERT INTO lignes_devis (devis_id, type_ligne, produit_ref, designation, quantite, unite, "
                "prix_unitaire_ht, remise_pct, accord_id, taux_tva, total_ht) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (devis_id, l["type_ligne"], l.get("produit_ref"), l["designation"],
                 *(valeur_sql(l.get(c)) for c in ("quantite", "unite", "prix_unitaire_ht")),
                 valeur_sql(l.get("remise_pct") or 0), l.get("accord_id"),
                 valeur_sql(l.get("taux_tva")), valeur_sql(l.get("total_ht"))),
            )
        con.execute(
            "INSERT INTO devis_ia (devis_id, notes, regles_appliquees, mentions_obligatoires, "
            "points_a_verifier, duree_ms) VALUES (?, ?, ?, ?, ?, ?)",
            (devis_id, notes,
             *(json.dumps(devis.get(c) or [], ensure_ascii=False, default=str)
               for c in ("regles_appliquees", "mentions_obligatoires", "points_a_verifier")),
             duree_ms),
        )
    return devis_id


# ---------------------------------------------------------------------------
# POST /api/devis/{id}/validation : Bruno valide, corrige ou rejette (ticket #52)
# ---------------------------------------------------------------------------

CENTIME = Decimal("0.01")
PRECISION_HEURES = Decimal("0.001")


def arrondi(valeur: Decimal) -> Decimal:
    """Au centime, comme l'agent de P3 (ROUND_HALF_UP : 0,005 -> 0,01)."""
    return valeur.quantize(CENTIME, ROUND_HALF_UP)


def total_ligne(quantite: Decimal | None, prix: Decimal | None, remise_pct: Decimal | None) -> Decimal | None:
    if quantite is None or prix is None:
        return None
    return arrondi(quantite * prix * (1 - (remise_pct or Decimal(0)) / 100))


def calculer_totaux(lignes: list[dict]) -> dict:
    """Même calcul que l'agent : la TVA est arrondie une fois par taux, sur le HT de ce taux.
    Un montant ou un taux inconnu rend le total concerné inconnu (None) plutôt que faux."""
    if any(l["total_ht"] is None for l in lignes):
        return {"total_ht": None, "total_tva": None, "total_ttc": None}
    total_ht = arrondi(sum((l["total_ht"] for l in lignes), Decimal(0)))
    if any(l["taux_tva"] is None for l in lignes):
        return {"total_ht": total_ht, "total_tva": None, "total_ttc": None}
    par_taux: dict[Decimal, Decimal] = {}
    for l in lignes:
        par_taux[l["taux_tva"]] = par_taux.get(l["taux_tva"], Decimal(0)) + l["total_ht"]
    total_tva = sum((arrondi(base * taux / 100) for taux, base in par_taux.items()), Decimal(0))
    return {"total_ht": total_ht, "total_tva": total_tva, "total_ttc": total_ht + total_tva}


def ligne_visee(lignes: list[dict], correction: dict, devis_id: str) -> int:
    """Position dans `lignes` de la ligne que Bruno corrige (par id, sinon par produit_ref)."""
    if correction.get("id") is not None:
        trouvees = [i for i, l in enumerate(lignes) if l["id"] == correction["id"]]
        quoi = f"La ligne {correction['id']}"
    else:
        trouvees = [i for i, l in enumerate(lignes)
                    if l["type_ligne"] == "produit" and l["produit_ref"] == correction["produit_ref"]]
        quoi = f"Le produit {correction['produit_ref']}"
        if len(trouvees) > 1:
            raise ErreurAPI(422, "ENTREE_INVALIDE",
                            f"{quoi} figure sur plusieurs lignes du devis {devis_id} : "
                            "désigner la ligne par son id.")
    if not trouvees:
        raise ErreurAPI(422, "ENTREE_INVALIDE", f"{quoi} n'est pas dans le devis {devis_id}.")
    return trouvees[0]


def appliquer_corrections(lignes: list[dict], corrections: list[dict], devis_id: str) -> None:
    """Change les quantités, ajuste la pose et recalcule les lignes touchées.

    L'agent place la ligne de pose juste après la ligne de son produit, avec un
    nombre d'heures proportionnel à la quantité : 2 fenêtres au lieu d'1, c'est
    deux fois plus d'heures. Si Bruno corrige aussi la pose, sa valeur l'emporte."""
    positions = [(ligne_visee(lignes, c, devis_id), Decimal(c["quantite"])) for c in corrections]
    corrigees_a_la_main = {i for i, _ in positions}
    touchees = set()
    for i, quantite in positions:
        ligne = lignes[i]
        ancienne = ligne["quantite"]
        ligne["quantite"] = quantite
        touchees.add(i)
        pose = i + 1
        if (ligne["type_ligne"] == "produit" and pose < len(lignes)
                and lignes[pose]["type_ligne"] == "pose" and pose not in corrigees_a_la_main
                and ancienne and lignes[pose]["quantite"] is not None):
            heures = lignes[pose]["quantite"] * quantite / ancienne
            lignes[pose]["quantite"] = heures.quantize(PRECISION_HEURES, ROUND_HALF_UP).normalize()
            touchees.add(pose)
    for i in touchees:
        l = lignes[i]
        l["total_ht"] = total_ligne(l["quantite"], l["prix_unitaire_ht"], l["remise_pct"])


def maintenant_paris() -> str:
    return datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")


def valider_devis(devis_id: str, decision: str, corrections: list[dict], valide_par: str,
                  duree_validation_ms: int | None = None) -> None:
    """Enregistre la décision de Bruno. `decision` : "valide" ou "rejete".

    Validé : quantités corrigées, lignes et totaux recalculés, statut envoye.
    Rejeté : le devis reste tel quel (corrections ignorées), statut refuse.
    Seul un devis `a_valider` peut l'être : sinon 409."""
    with connexion_ecriture() as con:  # une seule transaction : tout ou rien
        d = con.execute("SELECT statut FROM devis WHERE id = ?", (devis_id,)).fetchone()
        if d is None:
            raise ErreurAPI(404, "DEVIS_INTROUVABLE", f"Le devis {devis_id} n'existe pas.")
        if d["statut"] != "a_valider":
            raise ErreurAPI(409, "DEVIS_DEJA_TRAITE",
                            f"Le devis {devis_id} est au statut « {d['statut']} » : "
                            "seul un devis à valider peut être validé ou rejeté.")

        champs = {"valide_par": valide_par}
        if decision == "valide":
            champs |= {"statut": "envoye", "date_envoi": aujourd_hui().isoformat()}
            if corrections:
                lignes = [
                    {"id": l["id"], "type_ligne": l["type_ligne"], "produit_ref": l["produit_ref"],
                     "quantite": decimal_ou_none(l["quantite"]),
                     "prix_unitaire_ht": decimal_ou_none(l["prix_unitaire_ht"]),
                     "remise_pct": decimal_ou_none(l["remise_pct"]),
                     "taux_tva": decimal_ou_none(l["taux_tva"]), "total_ht": decimal_ou_none(l["total_ht"])}
                    for l in con.execute("SELECT * FROM lignes_devis WHERE devis_id = ? ORDER BY id", (devis_id,))
                ]
                appliquer_corrections(lignes, corrections, devis_id)
                for l in lignes:
                    con.execute("UPDATE lignes_devis SET quantite = ?, total_ht = ? WHERE id = ?",
                                (valeur_sql(l["quantite"]), valeur_sql(l["total_ht"]), l["id"]))
                champs |= {c: valeur_sql(v) for c, v in calculer_totaux(lignes).items()}
        else:
            champs["statut"] = "refuse"

        colonnes = ", ".join(f"{c} = ?" for c in champs)
        maj = con.execute(f"UPDATE devis SET {colonnes} WHERE id = ? AND statut = 'a_valider'",
                          (*champs.values(), devis_id))
        if maj.rowcount != 1:  # validé entre-temps par une autre requête
            raise ErreurAPI(409, "DEVIS_DEJA_TRAITE", f"Le devis {devis_id} vient d'être traité.")
        con.execute("UPDATE devis_ia SET duree_validation_ms = ?, date_validation = ? WHERE devis_id = ?",
                    (duree_validation_ms, maintenant_paris(), devis_id))


# ---------------------------------------------------------------------------
# GET /api/brief : le point du matin (ticket #54, bonus)
# ---------------------------------------------------------------------------

JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
NB_DEVIS_A_RELANCER_CITES = 3


def date_en_lettres(d: date) -> str:
    return f"{JOURS_SEMAINE[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def pluriel(n: int, singulier: str, pluriel_: str | None = None) -> str:
    return f"{n} {singulier if n == 1 else (pluriel_ or singulier + 's')}"


def euros(valeur: Decimal | None) -> str:
    if valeur is None:
        return "montant inconnu"
    entier, decimales = f"{valeur:.2f}".split(".")
    return f"{int(entier):,}".replace(",", " ") + f",{decimales} €"


def brief(jour: date | None = None) -> dict:
    """Le point du jour, écrit par le code à partir des vraies données (pas de LLM :
    gratuit, instantané, et rien d'inventé). Alertes : seulement celles qui demandent
    d'agir (urgent, attention) ; les devis sans réponse sont résumés dans le texte."""
    jour = jour or aujourd_hui()
    a_valider = lister_devis("a_valider")
    toutes = alertes(jour)
    a_agir = [a for a in toutes if a["niveau"] in ("urgent", "attention")]
    sans_reponse = [a for a in toutes if a["type"] == "devis_sans_reponse"]

    phrases = [f"Bonjour Bruno, nous sommes le {date_en_lettres(jour)}."]

    if a_valider:
        cites = ", ".join(f"{d['id']} ({d['client'] or 'client inconnu'}, {euros(d['total_ht'])} HT)"
                          for d in a_valider)
        phrases.append(f"{pluriel(len(a_valider), 'devis', 'devis')} préparé"
                       f"{'s' if len(a_valider) > 1 else ''} par le copilote "
                       f"{'attendent' if len(a_valider) > 1 else 'attend'} votre validation : {cites}.")
    else:
        phrases.append("Aucun devis n'attend votre validation.")

    expirent: dict[date, list[str]] = {}
    for a in toutes:
        if a["type"] == "accord_expire":
            expirent.setdefault(a["date_echeance"], []).append(a["fournisseur"])
    for fin, fournisseurs in sorted(expirent.items()):
        jours = (fin - jour).days
        quand = "aujourd'hui" if jours == 0 else f"dans {pluriel(jours, 'jour')}"
        if len(fournisseurs) == 1:
            phrases.append(f"L'accord avec {fournisseurs[0]} expire le {date_fr(fin)}, {quand} : "
                           "pensez à le renégocier.")
        else:
            phrases.append(f"{len(fournisseurs)} accords fournisseurs expirent le {date_fr(fin)}, {quand} "
                           f"({', '.join(fournisseurs)}) : pensez à les renégocier.")

    hors_accord = [f"{a['produit_ref']} ({a['fournisseur']})" for a in toutes if a["type"] == "hors_accord"]
    if hors_accord:
        phrases.append(f"Hors accord, prix d'achat sans remise : {', '.join(hors_accord)}.")

    if sans_reponse:
        recents = sorted(sans_reponse, key=lambda a: a["date_envoi"], reverse=True)[:NB_DEVIS_A_RELANCER_CITES]
        cites = ", ".join(f"{a['cible']['id']} (envoyé le {date_fr(date.fromisoformat(a['date_envoi']))})"
                          for a in recents)
        phrases.append(f"{pluriel(len(sans_reponse), 'devis', 'devis')} envoyé{'s' if len(sans_reponse) > 1 else ''} "
                       f"{'attendent' if len(sans_reponse) > 1 else 'attend'} une réponse depuis plus de "
                       f"{JOURS_SANS_REPONSE} jours : à relancer, en commençant par les plus récents : {cites}.")

    if len(phrases) == 2 and not a_valider:
        phrases.append("Rien d'urgent aujourd'hui.")

    return {"date": jour, "texte": " ".join(phrases), "alertes": a_agir, "devis_a_valider": a_valider}
