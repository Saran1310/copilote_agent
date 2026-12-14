"""Ingestion du suivi des devis (onglet « suivi devis 2026 (vrai) »), selon le contrat §2.

  * statuts et TVA : correspondances du contrat ;
  * lignes marquées « DOUBLON » : supprimées, tracées dans anomalies (action ignoree) ;
  * lignes marquées « doublon ? » : gardées et signalées (a_verifier) ;
  * pas de lignes de devis : le suivi ne donne pas les quantités, seulement le total.

Les identifiants client et chantier sont résolus ensuite par run_all.

Usage seul : python -m src.ingest.devis
"""

from __future__ import annotations

import pandas as pd

from .common import JournalAnomalies, NotesLigne, lire_onglet, trouver_fichier
from .normalize import (
    TAUX_TVA_VALIDES,
    cle_texte,
    date_inversion_possible,
    decouper_liste,
    est_vide,
    format_date,
    normaliser_espaces,
    normaliser_numero,
    normaliser_statut,
    parse_date,
    parse_montant,
    parse_relances,
    parse_tva,
    texte_brut,
)

TABLE = "devis"
ONGLET = "suivi devis 2026 (vrai)"
LIGNE_ENTETE = 2
COLONNES = {
    "N°": "numero", "date": "date", "client": "client", "ville": "ville", "objet": "objet",
    "montant": "montant", "TVA?": "tva", "statut": "statut", "relance": "relance", "remarque": "remarque",
}
STATUTS_ENVOYES = ("envoye", "signe", "refuse")  # date_envoi = date du devis pour l'historique

# Colonnes qui doivent être identiques pour qu'une ligne « DOUBLON » ait une jumelle.
CLE_DOUBLON = ["id", "date_creation", "client_cle", "ville_cle", "objet_cle", "total_ht", "taux_tva", "statut"]


def _date(brute, notes: NotesLigne, fichier: str) -> str | None:
    jour = parse_date(brute)
    if jour is None:
        probleme = "date absente" if est_vide(brute) else "date illisible"
        notes.ajouter(fichier, probleme, "a_verifier", champ="date_creation", brute=brute)
        return None
    forme = format_date(brute)
    if forme == "excel":
        if date_inversion_possible(jour):
            notes.ajouter(fichier, "date Excel, jour et mois peut-être inversés", "a_verifier",
                          champ="date_creation", brute=brute)
    elif forme == "nn/nn":
        notes.ajouter(fichier, "date sans année : 2026 ajoutée", "corrigee", champ="date_creation", brute=brute)
    else:
        notes.compter(fichier, "date_creation", "date texte convertie en ISO", brute, jour.isoformat())
    return jour.isoformat()


def _tva(brute, notes: NotesLigne, fichier: str) -> float | None:
    taux, rge = parse_tva(brute)
    if taux is None:
        probleme = "TVA absente" if est_vide(brute) else "TVA inconnue (?)"
        notes.ajouter(fichier, probleme, "a_verifier", champ="taux_tva", brute=brute)
        return None
    if taux not in TAUX_TVA_VALIDES:
        notes.ajouter(fichier, "taux de TVA hors 5,5 / 10 / 20 %", "a_verifier", champ="taux_tva", brute=brute)
    if taux == 5.5 and not rge:
        notes.ajouter(fichier, "TVA 5,5 % sans mention RGE", "a_verifier", champ="taux_tva", brute=brute)
    if isinstance(brute, str):
        notes.compter(fichier, "taux_tva", "TVA texte convertie en %", brute, taux)
    return taux


def _statut_et_relances(statut_brut, relance_brute, notes: NotesLigne, fichier: str) -> tuple[str, int | None]:
    statut, relances_statut = normaliser_statut(statut_brut)
    if est_vide(statut_brut):
        notes.ajouter(fichier, "statut vide (inconnu)", "a_verifier", champ="statut")
    elif cle_texte(statut_brut) == "ok":
        notes.ajouter(fichier, "statut « ok » pris pour signé (à confirmer)", "corrigee",
                      champ="statut", brute=statut_brut)
    elif statut == "inconnu":
        notes.ajouter(fichier, "statut non reconnu", "a_verifier", champ="statut", brute=statut_brut)
    elif statut_brut != statut:
        notes.compter(fichier, "statut", "statut ramené à la liste du contrat", statut_brut, statut)

    relances = parse_relances(relance_brute)
    if relances is None and not est_vide(relance_brute):
        notes.ajouter(fichier, "relance illisible", "a_verifier", champ="nb_relances", brute=relance_brute)
    elif cle_texte(relance_brute) in ("x", "oui"):
        notes.compter(fichier, "nb_relances", "« x » / « oui » compté comme 1 relance", relance_brute, 1)

    if relances_statut is not None:
        if est_vide(relance_brute):
            notes.ajouter(fichier, "relances lues dans le statut (colonne relance vide)", "corrigee",
                          champ="nb_relances", brute=statut_brut)
            relances = relances_statut
        elif relances != relances_statut:
            notes.ajouter(fichier, "relances différentes entre la colonne et le statut (la colonne fait foi)",
                          "a_verifier",
                          champ="nb_relances", brute=f"relance={relance_brute} ; statut={statut_brut}")
    return statut, relances


def lire_lignes(path, journal: JournalAnomalies) -> list[dict]:
    """Normalise chaque ligne non vide ; les anomalies restent en attente dans row['_notes']."""
    fichier = path.name
    brut = lire_onglet(path, ONGLET, LIGNE_ENTETE, COLONNES)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if all(est_vide(r[c]) for c in COLONNES.values()):
            journal.ajouter(fichier, "ligne vide", "ignoree", ligne=ligne, table=TABLE)
            continue
        notes = NotesLigne()

        numero = normaliser_numero(r["numero"])
        if numero is None:
            numero = normaliser_espaces(r["numero"]) or f"SANS-NUMERO-L{ligne}"
            notes.ajouter(fichier, "numéro de devis non reconnu", "a_verifier", champ="id", brute=r["numero"])
        elif numero != texte_brut(r["numero"]):
            notes.compter(fichier, "id", "numéro mis au format D2026-XXX", r["numero"], numero)

        for champ, colonne in (("client_source", "client"), ("chantier_id", "ville")):
            if est_vide(r[colonne]):
                notes.ajouter(fichier, f"{colonne} absent(e)", "a_verifier", champ=champ)

        montant = parse_montant(r["montant"])
        if montant is None:
            probleme = "montant absent" if est_vide(r["montant"]) else "montant illisible"
            notes.ajouter(fichier, probleme, "a_verifier", champ="total_ht", brute=r["montant"])
        elif isinstance(r["montant"], str):
            notes.compter(fichier, "total_ht", "montant texte converti en nombre", r["montant"], montant)

        taux = _tva(r["tva"], notes, fichier)
        statut, relances = _statut_et_relances(r["statut"], r["relance"], notes, fichier)
        date_creation = _date(r["date"], notes, fichier)
        objets = decouper_liste(r["objet"])

        total_tva = None if montant is None or taux is None else round(montant * taux / 100, 2)
        lignes.append({
            "ligne_source": ligne,
            "id": numero,
            "numero_origine": texte_brut(r["numero"]),
            "client_source": texte_brut(r["client"]),
            "client_cle": cle_texte(r["client"]),
            "ville": normaliser_espaces(r["ville"]),
            "ville_cle": cle_texte(r["ville"]),
            "objet_cle": cle_texte(", ".join(objets)) if objets else None,
            "objets": objets,  # interne : sert à produits_alias, pas stocké
            "statut": statut,
            "statut_source": texte_brut(r["statut"]),
            "date_creation": date_creation,
            "date_creation_source": texte_brut(r["date"]),
            "date_envoi": date_creation if statut in STATUTS_ENVOYES else None,
            "date_reponse": None,
            "nb_relances": relances,
            "nb_relances_source": texte_brut(r["relance"]),
            "taux_tva": taux,
            "taux_tva_source": texte_brut(r["tva"]),
            "total_ht": montant,
            "total_ht_source": texte_brut(r["montant"]),
            "total_tva": total_tva,
            "total_ttc": None if total_tva is None else round(montant + total_tva, 2),
            "remarque": normaliser_espaces(r["remarque"]),
            "genere_par_ia": False,
            "valide_par": None,
            "duree_preparation_min": None,
            "_notes": notes,
        })
    return lignes


def _cle(ligne: dict) -> tuple:
    return tuple(str(ligne[c]) for c in CLE_DOUBLON)


def supprimer_doublons(lignes: list[dict], journal: JournalAnomalies, fichier: str) -> tuple[list[dict], dict]:
    """Retire les lignes dont la remarque est « DOUBLON » (contrat §2) et les trace.

    Renvoie (lignes gardées, {ligne_source gardée: ligne_source supprimée jumelle}).
    """
    gardees = [l for l in lignes if cle_texte(l["remarque"]) != "doublon"]
    supprimees = [l for l in lignes if cle_texte(l["remarque"]) == "doublon"]
    jumelles = {}
    for doublon in supprimees:
        jumelle = next((l for l in gardees if _cle(l) == _cle(doublon)), None)
        if jumelle is None:
            probleme = "doublon : ligne marquée DOUBLON supprimée (aucune ligne identique trouvée)"
        else:
            jumelles[jumelle["ligne_source"]] = doublon["ligne_source"]
            probleme = f"doublon : ligne marquée DOUBLON supprimée, identique à la ligne {jumelle['ligne_source']}"
        journal.ajouter(fichier, probleme, "ignoree", ligne=doublon["ligne_source"], table=TABLE,
                        id_cible=doublon["id"], champ="remarque", brute=doublon["numero_origine"])

    vus: dict[str, int] = {}
    for l in gardees:
        if l["id"] in vus:
            raise ValueError(f"{fichier} : identifiant {l['id']} en double (lignes {vus[l['id']]} et "
                             f"{l['ligne_source']}) sans marque DOUBLON")
        vus[l["id"]] = l["ligne_source"]
    return gardees, jumelles


def signaler_doublons_possibles(devis: pd.DataFrame, jumelles: dict, journal: JournalAnomalies, fichier: str) -> None:
    """Même client, objet et montant sous deux numéros ; et toutes les remarques « doublon ? »."""
    semblables: dict[int, list[str]] = {}
    for _, groupe in devis.groupby(["client_cle", "objet_cle", "total_ht"], dropna=True):
        if len(groupe) > 1:
            for ligne, id_devis in zip(groupe["ligne_source"], groupe["id"]):
                semblables[ligne] = [i for i in groupe["id"] if i != id_devis]

    for _, d in devis.iterrows():
        marque = cle_texte(d["remarque"]) == "doublon ?"
        ligne = d["ligne_source"]
        if ligne in semblables:
            probleme = f"doublon possible : même client, objet et montant que {', '.join(semblables[ligne])}"
            if marque:
                probleme += " (remarque « doublon ? » de Bruno)"
        elif marque and ligne in jumelles:
            probleme = (f"doublon ? signalé par Bruno : sa jumelle (ligne {jumelles[ligne]}, "
                        "marquée DOUBLON) a été supprimée")
        elif marque:
            probleme = "doublon ? signalé par Bruno : aucune ligne avec même client, objet et montant"
        else:
            continue
        journal.ajouter(fichier, probleme, "a_verifier", ligne=ligne, table=TABLE, id_cible=d["id"],
                        champ="remarque", brute=d["remarque"])


def extraire(path, journal: JournalAnomalies) -> pd.DataFrame:
    fichier = path.name
    lignes = lire_lignes(path, journal)
    lignes, jumelles = supprimer_doublons(lignes, journal, fichier)
    for l in lignes:
        l.pop("_notes").reporter(journal, ligne=l["ligne_source"], table=TABLE, id_cible=l["id"])
    devis = pd.DataFrame(lignes)
    signaler_doublons_possibles(devis, jumelles, journal, fichier)
    return devis


def main() -> None:
    journal = JournalAnomalies()
    devis = extraire(trouver_fichier("devis"), journal)
    print(f"devis : {len(devis)} lignes ; statuts {devis['statut'].value_counts().to_dict()}")
    print(journal.dataframe().groupby(["action", "probleme"]).size().to_string())


if __name__ == "__main__":
    main()
