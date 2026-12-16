"""Vieux devis PDF (04-Devis-anciens) -> lignes_devis.

Usage seul (depuis la racine du dépôt) : python -m src.ingest.devis_pdf

Lecture par position (PyMuPDF) : la désignation est à gauche, le montant de la ligne
à droite sur la même hauteur ; les totaux sont au centre. pdftotext décale certains
montants d'une ligne : on ne l'utilise pas.

Règles (contrat §2, consignes P1) :
- « 3 x Porte-fenêtre PVC  2 670.00 € » -> ligne produit, quantité 3, total 2 670,
  prix unitaire = total / quantité ; la réf vient de produits_alias.
- « Pose et dépose  780 € » ou « Pose incluse ?  - » -> ligne pose (unité h, heures inconnues).
- Rattachement à un devis du suivi seulement si le numéro (normalisé comme dans le suivi)
  existe ET que le client est le même. Sinon : aucune ligne, anomalie a_verifier.
  Rien n'est rattaché par déduction (nom du fichier, montant, ville…).
- Les incohérences (totaux, TVA, attestation, nom du fichier) sont signalées, jamais corrigées.
- Toutes les lignes lues sont aussi écrites dans data/clean/devis_pdf/lignes_extraites.csv,
  rattachées ou non, pour qu'une personne puisse décider ensuite.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pymupdf

from .common import JournalAnomalies
from .graphe import texte_csv
from .normalize import TAUX_TVA_VALIDES, cle_reference, cle_texte, normaliser_espaces, normaliser_numero, \
    parse_montant, parse_pourcentage

TABLE = "lignes_devis"
BANDEAU = "donnees fictives"
X_TOTAUX = 250       # les totaux commencent vers x = 300
X_MONTANTS = 450     # les montants de ligne vers x = 490-540
TOLERANCE_Y = 2.0
ECART_CENTIMES = 0.005

COLONNES_EXTRAITES = [
    "fichier", "numero_pdf", "client_pdf", "ville_pdf", "devis_id", "ordre", "type_ligne", "produit_ref",
    "designation", "quantite", "quantite_source", "unite", "prix_unitaire_ht", "prix_unitaire_ht_source",
    "remise_pct", "accord_id", "taux_tva", "taux_tva_source", "total_ht", "total_ht_source",
]


# ---------------------------------------------------------------------------
# Lecture d'un PDF
# ---------------------------------------------------------------------------

def lignes_texte(chemin: Path) -> list[tuple[float, float, str]]:
    """(x, y, texte) de chaque ligne de texte, triées de haut en bas puis de gauche à droite."""
    sortie = []
    with pymupdf.open(chemin) as doc:
        for page_no, page in enumerate(doc):
            for bloc in page.get_text("dict")["blocks"]:
                for ligne in bloc.get("lines", []):
                    texte = normaliser_espaces("".join(s["text"] for s in ligne["spans"]))
                    if texte:
                        x0, y0 = ligne["bbox"][:2]
                        sortie.append((round(x0, 1), round(y0 + 10_000 * page_no, 1), texte))
    return sorted(sortie, key=lambda t: (t[1], t[0]))


def analyser(elements: list[tuple[float, float, str]]) -> dict:
    """Structure un devis à partir de ses lignes de texte positionnées."""
    devis = {"numero": None, "client": None, "ville": None, "entete": None, "total_ht": None,
             "tva": None, "ttc": None, "attestation": None, "lignes": []}
    elements = [e for e in elements if BANDEAU not in cle_texte(e[2])]
    y_client = None
    for x, y, texte in elements:
        if m := re.match(r"DEVIS\s+n\S*\s+(.+)$", texte, re.IGNORECASE):
            devis["numero"] = m.group(1).strip()
        elif m := re.match(r"Client\s*:\s*(.+)$", texte, re.IGNORECASE):
            devis["client"], y_client = m.group(1).strip(), y
        elif m := re.match(r"Total HT\s+(\S+)$", texte, re.IGNORECASE):
            devis["total_ht"] = m.group(1)
        elif m := re.match(r"TVA\s+(\S+%)\s+(\S+)$", texte, re.IGNORECASE):
            devis["tva"] = (m.group(1), m.group(2))
        elif m := re.match(r"TTC\s+(\S+)$", texte, re.IGNORECASE):
            devis["ttc"] = m.group(1)
        elif m := re.match(r"Attestation TVA r\S*duite\s*:\s*(.+)$", texte, re.IGNORECASE):
            devis["attestation"] = m.group(1).strip()
    if y_client is not None:  # la ville est la ligne juste sous le client, même colonne
        x_client = next(x for x, y, _ in elements if y == y_client and x >= X_TOTAUX)
        sous = [(y, t) for x, y, t in elements if abs(x - x_client) < 1 and y > y_client]
        devis["ville"] = min(sous)[1] if sous else None
    if elements:
        devis["entete"] = elements[0][2]

    y_totaux = min((y for x, y, t in elements if t.lower().startswith("total ht")), default=float("inf"))
    y_debut = (y_client or 0) + 20
    gauches = [(y, t) for x, y, t in elements
               if x < X_TOTAUX and y_debut < y < y_totaux and not t.lower().startswith("attestation")]
    droites = [(y, t) for x, y, t in elements if x >= X_MONTANTS and y_debut < y < y_totaux]
    for ordre, (y, texte) in enumerate(gauches, start=1):
        montants = [t for yy, t in droites if abs(yy - y) <= TOLERANCE_Y]
        devis["lignes"].append({"ordre": ordre, "texte": texte, "montant": montants[0] if montants else None})
    return devis


def lire_pdf(chemin: Path) -> dict:
    return analyser(lignes_texte(chemin))


def decouper_ligne(texte: str) -> tuple[str | None, str]:
    """'3 x Porte-fenêtre PVC' -> ('3', 'Porte-fenêtre PVC') ; 'Pose et dépose' -> (None, 'Pose et dépose')."""
    m = re.match(r"(\d+(?:[.,]\d+)?)\s*[xX×]\s*(.+)$", texte)
    return (m.group(1), m.group(2).strip()) if m else (None, texte.strip())


def est_pose(designation: str) -> bool:
    return cle_texte(designation).startswith("pose")


# ---------------------------------------------------------------------------
# Construction des lignes et contrôles
# ---------------------------------------------------------------------------

def _rattacher(pdf: dict, suivi: dict[str, str]) -> tuple[str | None, str | None]:
    """(devis_id, problème). suivi : id normalisé -> client tel qu'écrit dans le suivi."""
    numero = normaliser_numero(pdf["numero"])
    if numero is None:
        return None, "numéro du PDF au format inconnu, aucun rattachement au suivi"
    if numero not in suivi:
        return None, f"numéro du PDF absent du suivi, aucun rattachement : {numero}"
    if cle_texte(suivi[numero]) != cle_texte(pdf["client"]):
        return None, (f"numéro du PDF présent dans le suivi pour un autre client, aucun rattachement : "
                      f"{numero} ({suivi[numero]})")
    return numero, None


def _client_du_fichier(nom_fichier: str) -> str | None:
    """'devis_Pasquier_3.pdf' -> 'Pasquier'."""
    m = re.match(r"devis_(.+?)_\d+$", Path(nom_fichier).stem, re.IGNORECASE)
    return m.group(1) if m else None


def construire(pdf: dict, fichier: str, devis_id: str | None, refs: dict[str, str],
               prix_bruno: dict[str, float], journal: JournalAnomalies) -> list[dict]:
    """Lignes du PDF au format lignes_devis (+ contexte), avec les contrôles ligne par ligne."""
    numero = pdf["numero"]
    taux_source = pdf["tva"][0] if pdf["tva"] else None
    taux = parse_pourcentage(taux_source)
    lignes = []
    for brute in pdf["lignes"]:
        quantite_source, designation = decouper_ligne(brute["texte"])
        pose = est_pose(designation)
        total = parse_montant(brute["montant"])
        quantite = parse_montant(quantite_source)
        ref = None if pose else refs.get(cle_reference(designation))
        prix_unitaire = round(total / quantite, 2) if total is not None and quantite else None

        def signaler(probleme, champ, valeur):
            journal.ajouter(fichier, probleme, "a_verifier", ligne=brute["ordre"], table=TABLE, id_cible=numero,
                            champ=champ, brute=valeur)

        if total is None:
            signaler("ligne sans montant" + (" (pose peut-être incluse)" if pose else ""), "total_ht",
                     brute["montant"] if brute["montant"] is not None else brute["texte"])
        if not pose and quantite is None:
            signaler("ligne produit sans quantité", "quantite", brute["texte"])
        if ref is not None and prix_unitaire is not None and abs(prix_unitaire - prix_bruno[ref]) > ECART_CENTIMES:
            signaler(f"prix unitaire différent du tarif perso : {prix_bruno[ref]:.2f} € au tarif",
                     "prix_unitaire_ht",
                     brute["montant"])
        lignes.append({
            "fichier": fichier, "numero_pdf": numero, "client_pdf": pdf["client"], "ville_pdf": pdf["ville"],
            "devis_id": devis_id, "ordre": brute["ordre"], "type_ligne": "pose" if pose else "produit",
            "produit_ref": ref, "designation": designation, "quantite": quantite,
            "quantite_source": quantite_source, "unite": "h" if pose else "u",
            "prix_unitaire_ht": prix_unitaire, "prix_unitaire_ht_source": None,  # calculé : total / quantité
            "remise_pct": 0.0, "accord_id": None, "taux_tva": taux, "taux_tva_source": taux_source,
            "total_ht": total, "total_ht_source": brute["montant"],
        })
    return lignes


def controler_totaux(pdf: dict, lignes: list[dict], fichier: str, journal: JournalAnomalies,
                     total_suivi: float | None = None) -> None:
    """Somme des lignes, TVA, TTC, attestation, nom du fichier : signalés, jamais corrigés."""
    numero = pdf["numero"]

    def signaler(probleme, champ, valeur):
        journal.ajouter(fichier, probleme, "a_verifier", table=TABLE, id_cible=numero, champ=champ, brute=valeur)

    total_ht = parse_montant(pdf["total_ht"])
    somme = round(sum(l["total_ht"] for l in lignes if l["total_ht"] is not None), 2)
    if total_ht is None:
        signaler("total HT absent du PDF", "total_ht", pdf["total_ht"])
    elif abs(somme - total_ht) > ECART_CENTIMES:
        signaler(f"somme des lignes différente du total HT : {somme:.2f} €", "total_ht", pdf["total_ht"])
    if total_suivi is not None and total_ht is not None and abs(total_suivi - total_ht) > ECART_CENTIMES:
        signaler(f"total HT différent du suivi : {total_suivi:.2f} € au suivi", "total_ht", pdf["total_ht"])

    taux_source, montant_tva_source = pdf["tva"] or (None, None)
    taux, montant_tva = parse_pourcentage(taux_source), parse_montant(montant_tva_source)
    if taux is None:
        signaler("taux de TVA absent du PDF", "taux_tva", taux_source)
    elif taux not in TAUX_TVA_VALIDES:
        signaler("taux de TVA hors 5,5 / 10 / 20 %", "taux_tva", taux_source)
    if taux is not None and total_ht is not None and montant_tva is not None \
            and abs(round(total_ht * taux / 100, 2) - montant_tva) > ECART_CENTIMES:
        signaler(f"montant de TVA différent de total HT × taux : {round(total_ht * taux / 100, 2):.2f} € attendus",
                 "total_tva", montant_tva_source)
    ttc = parse_montant(pdf["ttc"])
    if ttc is not None and total_ht is not None and montant_tva is not None \
            and abs(round(total_ht + montant_tva, 2) - ttc) > ECART_CENTIMES:
        signaler(f"TTC différent de HT + TVA : {round(total_ht + montant_tva, 2):.2f} € attendus",
                 "total_ttc", pdf["ttc"])
    if pdf["attestation"] and "non" in cle_texte(pdf["attestation"]).split():
        signaler(f"TVA réduite avec attestation non fournie : {taux_source}", "taux_tva",
                 f"Attestation : {pdf['attestation']}")

    nom = _client_du_fichier(fichier)
    if nom and pdf["client"] and cle_texte(nom) not in cle_texte(pdf["client"]):
        signaler(f"nom du fichier différent du client du PDF : {nom}", "client", pdf["client"])


def extraire(chemins: list[Path], devis: pd.DataFrame, produits: pd.DataFrame,
             journal: JournalAnomalies) -> pd.DataFrame:
    """Toutes les lignes lues dans les PDF (COLONNES_EXTRAITES), rattachées ou non (devis_id).

    La réf d'une ligne vient des produits de Bruno, par sa réf ou sa désignation à la casse
    et aux accents près (même règle que produits_alias).
    """
    suivi = dict(zip(devis["id"], devis["client_source"]))
    totaux_suivi = dict(zip(devis["id"], devis["total_ht"]))
    bruno = produits[produits["catalogue"] == "bruno"]
    refs = {cle_reference(a): r for r, n in zip(bruno["ref"], bruno["nom"]) for a in (r, n)}
    prix_bruno = dict(zip(bruno["ref"], bruno["prix_vente_ht"]))

    toutes = []
    for chemin in sorted(chemins, key=lambda p: p.name):
        pdf = lire_pdf(chemin)
        devis_id, probleme = _rattacher(pdf, suivi)
        if probleme:
            journal.ajouter(chemin.name, probleme, "a_verifier", table=TABLE, id_cible=pdf["numero"],
                            champ="devis_id", brute=f"{pdf['numero']} / {pdf['client']} / {pdf['ville']}")
        lignes = construire(pdf, chemin.name, devis_id, refs, prix_bruno, journal)
        total_suivi = totaux_suivi.get(devis_id) if devis_id else None
        controler_totaux(pdf, lignes, chemin.name, journal,
                         None if total_suivi is None or pd.isna(total_suivi) else float(total_suivi))
        toutes.extend(lignes)
    return pd.DataFrame(toutes, columns=COLONNES_EXTRAITES)


def lignes_devis(extraites: pd.DataFrame) -> pd.DataFrame:
    """Seules les lignes rattachées à un devis du suivi vont dans la table lignes_devis."""
    return extraites[extraites["devis_id"].notna()].reset_index(drop=True)


def ecritures_produits(extraites: pd.DataFrame) -> list[tuple[str, str, int, str]]:
    """Désignations de produits lues dans les PDF, pour produits_alias (source devis_pdf)."""
    produits = extraites[extraites["type_ligne"] == "produit"]
    return [(d, "devis_pdf", o, f) for d, o, f in zip(produits["designation"], produits["ordre"], produits["fichier"])]


def ecrire(extraites: pd.DataFrame, dossier: Path) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "lignes_extraites.csv"
    extraites.astype(object).map(texte_csv).to_csv(chemin, index=False, encoding="utf-8", lineterminator="\n")
    return chemin


if __name__ == "__main__":
    from .common import RAW_DIR, trouver_dossier

    for chemin in sorted(trouver_dossier("devis_pdf", RAW_DIR).glob("*.pdf")):
        pdf = lire_pdf(chemin)
        print(f"{chemin.name} : {pdf['numero']} / {pdf['client']} / {pdf['ville']} / HT {pdf['total_ht']}")
        for ligne in pdf["lignes"]:
            print(f"    {ligne['texte']:<35} {ligne['montant']}")
