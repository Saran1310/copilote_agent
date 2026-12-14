"""Ingestion du planning des poses (planning poses 2026.xlsx).

La date de pose n'existe pas dans le fichier : elle est reconstruite à partir de
l'année 2026, du numéro de semaine ISO (« S12 ») et du jour (« mar », « Mardi »…).

Produit :
  * poses : une ligne par ligne Excel non vide ;
  * equipes : (ligne_source, poseur), une ligne par membre de l'équipe.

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
    normaliser_espaces,
    parse_jour,
    parse_nombre_fr,
    parse_semaine,
    texte_brut,
)

SOURCE = "poses"
ONGLET = "planning poses"
LIGNE_ENTETE = 2
COLONNES = {
    "semaine": "semaine", "jour": "jour", "équipe": "equipe", "client": "client", "adresse": "adresse",
    "ouvrage": "ouvrage", "heures prévues": "heures_prevues", "heures réelles": "heures_reelles", "note": "note",
}
POSEUR_ANONYME = "intérim"


def _heures(brute, champ: str, ligne: int, log: JournalAnomalies, obligatoire: bool) -> float | None:
    heures = parse_nombre_fr(brute)
    if heures is None:
        if est_vide(brute):
            libelle = "Heures prévues absentes" if obligatoire else "Heures réelles non saisies"
            log.ajouter(SOURCE, "valeur_manquante", libelle, ligne=ligne, champ=champ, a_trancher=True)
        else:
            log.ajouter(SOURCE, "ambigu", "Nombre d'heures illisible", ligne=ligne, champ=champ,
                        brute=brute, a_trancher=True)
        return None
    if heures < 0 or heures > 80:
        log.ajouter(SOURCE, "incoherence", "Nombre d'heures improbable", ligne=ligne, champ=champ,
                    brute=brute, retenue=heures, a_trancher=True)
    elif isinstance(brute, str):
        log.ajouter(SOURCE, "correction", "Heures texte converties en nombre", ligne=ligne, champ=champ,
                    brute=brute, retenue=heures)
    return round(heures, 2)


def signaler_conflits(poses: pd.DataFrame, equipes: pd.DataFrame, log: JournalAnomalies) -> None:
    """Même poseur nommé sur deux lignes le même jour (l'intérim, anonyme, est exclu)."""
    affectations = equipes[equipes["poseur"] != POSEUR_ANONYME].merge(
        poses[["ligne_source", "date_pose", "heures_prevues"]], on="ligne_source")
    affectations = affectations.dropna(subset=["date_pose"])
    for (jour, poseur), groupe in affectations.groupby(["date_pose", "poseur"]):
        if len(groupe) < 2:
            continue
        lignes = groupe["ligne_source"].tolist()
        total = groupe["heures_prevues"].sum()
        for ligne in lignes:
            autres = ", ".join(str(x) for x in lignes if x != ligne)
            log.ajouter(SOURCE, "ambigu", "Poseur affecté à plusieurs chantiers le même jour", ligne=ligne,
                        champ="equipe", brute=poseur,
                        retenue=f"{jour} : aussi ligne {autres} ({total:g} h prévues au total)", a_trancher=True)


def extraire(path, log: JournalAnomalies) -> tuple[pd.DataFrame, pd.DataFrame]:
    brut = lire_onglet(path, ONGLET, LIGNE_ENTETE, COLONNES)
    lignes, equipes = [], []
    formes_poseurs: dict[str, str] = {}
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if all(est_vide(r[c]) for c in COLONNES.values()):
            log.ajouter(SOURCE, "valeur_manquante", "Ligne vide ignorée", ligne=ligne)
            continue

        semaine = parse_semaine(r["semaine"])
        if semaine is None:
            log.ajouter(SOURCE, "ambigu", "Semaine illisible", ligne=ligne, champ="semaine",
                        brute=r["semaine"], a_trancher=True)
        jour = parse_jour(r["jour"])
        if jour is None:
            log.ajouter(SOURCE, "ambigu", "Jour illisible", ligne=ligne, champ="jour", brute=r["jour"], a_trancher=True)
        date_pose = date_iso_semaine(ANNEE, semaine, jour)

        membres = decouper_equipe(r["equipe"])
        if not membres:
            log.ajouter(SOURCE, "valeur_manquante", "Équipe absente", ligne=ligne, champ="equipe", a_trancher=True)
        for membre in membres:
            forme = formes_poseurs.setdefault(cle_texte(membre), membre)
            equipes.append({"ligne_source": ligne, "poseur": forme})

        for champ, colonne in (("client", "client"), ("adresse", "adresse"), ("ouvrage", "ouvrage")):
            if est_vide(r[colonne]):
                log.ajouter(SOURCE, "valeur_manquante", f"Colonne {champ} vide", ligne=ligne, champ=champ,
                            a_trancher=True)

        lignes.append({
            "ligne_source": ligne,
            "semaine_iso": semaine,
            "semaine_source": texte_brut(r["semaine"]),
            "jour_semaine": jour,
            "jour_source": texte_brut(r["jour"]),
            "date_pose": None if date_pose is None else date_pose.isoformat(),
            "equipe_source": texte_brut(r["equipe"]),
            "client_source": texte_brut(r["client"]),
            "client_cle": cle_texte(r["client"]),
            "ville": normaliser_espaces(r["adresse"]),
            "ville_cle": cle_texte(r["adresse"]),
            "ville_source": texte_brut(r["adresse"]),
            "ouvrage_source": texte_brut(r["ouvrage"]),
            "heures_prevues": _heures(r["heures_prevues"], "heures_prevues", ligne, log, obligatoire=True),
            "heures_prevues_source": texte_brut(r["heures_prevues"]),
            "heures_reelles": _heures(r["heures_reelles"], "heures_reelles", ligne, log, obligatoire=False),
            "heures_reelles_source": texte_brut(r["heures_reelles"]),
            "note": normaliser_espaces(r["note"]),
        })

    poses = pd.DataFrame(lignes)
    poses.insert(0, "pose_id", range(1, len(poses) + 1))
    equipes = pd.DataFrame(equipes, columns=["ligne_source", "poseur"]).drop_duplicates()
    signaler_conflits(poses, equipes, log)
    return poses, equipes


def main() -> None:
    log = JournalAnomalies()
    poses, equipes = extraire(trouver_fichier("planning"), log)
    print(f"poses : {len(poses)} lignes, {equipes['poseur'].nunique()} poseurs")
    print(log.dataframe().groupby(["description"]).size().to_string())


if __name__ == "__main__":
    main()
