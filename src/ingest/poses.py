"""Ingestion du planning des poses (planning poses 2026.xlsx), selon le contrat §2.

La table poses garde semaine et jour (pas de date). Pour repérer un poseur placé sur
deux chantiers le même jour, la date est reconstruite en interne (2026, semaine ISO, jour).

Usage seul : python -m src.ingest.poses
"""

from __future__ import annotations

import pandas as pd

from .common import JournalAnomalies, lire_onglet, trouver_fichier
from .normalize import (
    ANNEE,
    cle_texte,
    date_iso_semaine,
    decouper_equipe,
    est_vide,
    nom_jour,
    normaliser_espaces,
    parse_jour,
    parse_nombre_fr,
    parse_semaine,
    texte_brut,
)

TABLE = "poses"
ONGLET = "planning poses"
LIGNE_ENTETE = 2
COLONNES = {
    "semaine": "semaine", "jour": "jour", "équipe": "equipe", "client": "client", "adresse": "adresse",
    "ouvrage": "ouvrage", "heures prévues": "heures_prevues", "heures réelles": "heures_reelles", "note": "note",
}
POSEUR_ANONYME = "intérim"


def _heures(brute, champ, ligne, id_pose, fichier, journal: JournalAnomalies) -> float | None:
    heures = parse_nombre_fr(brute)
    if heures is None:
        libelles = {"heures_prevues": "heures prévues absentes", "heures_reelles": "heures réelles absentes"}
        probleme = libelles[champ] if est_vide(brute) else "nombre d'heures illisible"
        journal.ajouter(fichier, probleme, "a_verifier", ligne=ligne, table=TABLE, id_cible=id_pose,
                        champ=champ, brute=brute)
        return None
    if not 0 <= heures <= 80:
        journal.ajouter(fichier, "nombre d'heures improbable", "a_verifier", ligne=ligne, table=TABLE,
                        id_cible=id_pose, champ=champ, brute=brute)
    elif isinstance(brute, str):
        journal.compter(fichier, champ, "heures texte converties en nombre", brute, heures)
    return round(heures, 2)


def signaler_conflits(poses: pd.DataFrame, journal: JournalAnomalies, fichier: str) -> None:
    """Même poseur nommé sur deux lignes le même jour (l'intérim, anonyme, est exclu)."""
    affectations = []
    for _, p in poses.dropna(subset=["_date"]).iterrows():
        for membre in decouper_equipe(p["equipe"]):
            if cle_texte(membre) != cle_texte(POSEUR_ANONYME):
                affectations.append((p["_date"], cle_texte(membre), membre, p["id"], p["ligne_source"]))
    table = pd.DataFrame(affectations, columns=["date", "cle", "poseur", "id", "ligne"])
    for (jour, _), groupe in table.groupby(["date", "cle"]):
        if len(groupe) < 2:
            continue
        for _, a in groupe.iterrows():
            autres = ", ".join(f"pose {i}" for i in groupe["id"] if i != a["id"])
            journal.ajouter(fichier, f"poseur sur deux chantiers le même jour : {a['poseur']} le {jour}, "
                                     f"aussi {autres}", "a_verifier", ligne=a["ligne"], table=TABLE,
                            id_cible=a["id"], champ="equipe", brute=a["poseur"])


def extraire(path, journal: JournalAnomalies) -> pd.DataFrame:
    """Renvoie les poses ; « id » = rang d'insertion (le SERIAL attribuera la même valeur)."""
    fichier = path.name
    brut = lire_onglet(path, ONGLET, LIGNE_ENTETE, COLONNES)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if all(est_vide(r[c]) for c in COLONNES.values()):
            journal.ajouter(fichier, "ligne vide", "ignoree", ligne=ligne, table=TABLE)
            continue
        id_pose = len(lignes) + 1

        semaine = parse_semaine(r["semaine"])
        if semaine is None:
            journal.ajouter(fichier, "semaine illisible", "a_verifier", ligne=ligne, table=TABLE,
                            id_cible=id_pose, champ="semaine", brute=r["semaine"])
        jour = nom_jour(r["jour"])
        if jour is None:
            journal.ajouter(fichier, "jour illisible", "a_verifier", ligne=ligne, table=TABLE,
                            id_cible=id_pose, champ="jour", brute=r["jour"])
        elif jour != r["jour"]:
            journal.compter(fichier, "jour", "jour écrit en toutes lettres", r["jour"], jour)

        for champ, colonne in (("equipe", "equipe"), ("client_id", "client"), ("ville", "adresse"),
                               ("ouvrage", "ouvrage")):
            if est_vide(r[colonne]):
                journal.ajouter(fichier, f"colonne {colonne} vide", "a_verifier", ligne=ligne, table=TABLE,
                                id_cible=id_pose, champ=champ)

        date_pose = date_iso_semaine(ANNEE, semaine, parse_jour(r["jour"]))
        lignes.append({
            "id": id_pose,
            "ligne_source": ligne,
            "semaine": semaine,
            "semaine_source": texte_brut(r["semaine"]),
            "jour": jour,
            "jour_source": texte_brut(r["jour"]),
            "equipe": " + ".join(decouper_equipe(r["equipe"])) or None,
            "client_source": texte_brut(r["client"]),
            "client_cle": cle_texte(r["client"]),
            "ville": normaliser_espaces(r["adresse"]),
            "ouvrage": normaliser_espaces(r["ouvrage"]),
            "heures_prevues": _heures(r["heures_prevues"], "heures_prevues", ligne, id_pose, fichier, journal),
            "heures_reelles": _heures(r["heures_reelles"], "heures_reelles", ligne, id_pose, fichier, journal),
            "note": normaliser_espaces(r["note"]),
            "_date": None if date_pose is None else date_pose.isoformat(),
        })
    poses = pd.DataFrame(lignes)
    signaler_conflits(poses, journal, fichier)
    return poses


def main() -> None:
    journal = JournalAnomalies()
    poses = extraire(trouver_fichier("planning"), journal)
    print(f"poses : {len(poses)} lignes ; jours {poses['jour'].value_counts().to_dict()}")
    a = journal.dataframe()
    print(a.assign(cat=a["probleme"].str.split(" : ").str[0]).groupby(["action", "cat"]).size().to_string())


if __name__ == "__main__":
    main()
