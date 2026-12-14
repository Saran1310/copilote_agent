"""Lecture du référentiel (produits, règles RGE/TVA, accords) et de l'onglet
« tarifs perso » du suivi des devis.

Ces données vont dans le graphe (contrat §1) : ce module les nettoie, l'export en
CSV pour le graphe est fait par graphe.py. Taux et remises sont en pourcentage.

Usage seul : python -m src.ingest.referentiel
"""

from __future__ import annotations

import re

import pandas as pd

from .common import JournalAnomalies, lire_onglet, trouver_fichier
from .normalize import (
    est_vide,
    normaliser_espaces,
    parse_date,
    parse_nombre_fr,
    parse_oui_non,
    parse_pourcentage,
    texte_brut,
)

COLONNES_PRODUITS = {
    "Ref_Produit": "ref", "Categorie": "categorie", "Fournisseur": "fournisseur", "Designation": "nom",
    "Dimensions_Standard": "dimensions_standard", "Prix_Achat_HT": "prix_achat_ht", "Coefficient_Marge": "coef_marge",
    "Prix_Vente_Base_HT": "prix_vente_ht", "Temps_Pose_Heures": "temps_pose_h",
    "Taux_Horaire_Pose_HT": "taux_horaire_pose_ht", "Coef_Uw_Thermique": "coef_thermique", "Source_Catalogue": "source",
}
COLONNES_REGLES = {
    "Code_Regle": "id", "Categorie_Regle": "libelle", "Condition_Declenchement": "condition",
    "Seuil_Technique_Uw": "seuil", "Taux_TVA_Applicable": "taux_tva",
    "Majoration_Temps_Pose_Pct": "majoration_pct", "Mention_Obligatoire_Devis": "mention_obligatoire",
    "Source_Reglementaire": "source",
}
COLONNES_ACCORDS = {
    "Fournisseur": "fournisseur", "Accord_Actif": "actif", "Remise_Negociee_Pct": "remise_pct",
    "Date_Fin_Accord": "date_fin", "Note": "note",
}
COLONNES_TARIFS_PERSO = {
    "réf": "ref", "désignation": "nom", "prix achat HT": "prix_achat_ht", "prix vente": "prix_vente_ht",
    "fournisseur": "fournisseur", "MAJ": "maj",
}
CHAMPS_NUMERIQUES = ("prix_achat_ht", "coef_marge", "prix_vente_ht", "temps_pose_h", "taux_horaire_pose_ht",
                     "coef_thermique")
ARRONDIS = {"coef_marge": 3}
TYPES_REGLE = {"RGE": "RGE", "TVA": "TVA", "MAJ": "MAJORATION"}


def _nombre(brute, champ, fichier, table, id_cible, ligne, journal: JournalAnomalies) -> float | None:
    valeur = parse_nombre_fr(brute)
    if valeur is None:
        if not est_vide(brute):
            journal.ajouter(fichier, "valeur numérique illisible", "a_verifier", ligne=ligne, table=table,
                            id_cible=id_cible, champ=champ, brute=brute)
        return None
    valeur = round(valeur, ARRONDIS.get(champ, 2))
    if isinstance(brute, str) and "~" in brute:
        journal.ajouter(fichier, "prix approximatif (« ~ ») pris tel quel", "corrigee", ligne=ligne, table=table,
                        id_cible=id_cible, champ=champ, brute=brute)
    elif isinstance(brute, str):
        journal.compter(fichier, champ, "texte converti en nombre", brute, valeur)
    return valeur


def _pourcentage(brute, champ, fichier, table, id_cible, ligne, journal: JournalAnomalies) -> float | None:
    valeur = parse_pourcentage(brute)
    if valeur is None:
        if not est_vide(brute):
            journal.ajouter(fichier, "pourcentage illisible", "a_verifier", ligne=ligne, table=table,
                            id_cible=id_cible, champ=champ, brute=brute)
        return None
    journal.compter(fichier, champ, "pourcentage texte converti en nombre", brute, valeur)
    return valeur


def nom_fournisseur_bruno(brut) -> str | None:
    """Nom d'un fournisseur de Bruno sans la note entre parenthèses : 'Kpro (nouveau tarif?)' -> 'Kpro'."""
    texte = normaliser_espaces(re.sub(r"\(.*?\)", "", str(brut))) if not est_vide(brut) else None
    return texte or None


def extraire_produits(path, journal: JournalAnomalies) -> pd.DataFrame:
    fichier = path.name
    brut = lire_onglet(path, "Grille_Tarifs_Fournisseurs", 1, COLONNES_PRODUITS)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["ref"]):
            continue
        ref = normaliser_espaces(r["ref"])  # reprise telle quelle (contrat §1)
        produit = {
            "ref": ref, "nom": normaliser_espaces(r["nom"]), "categorie": normaliser_espaces(r["categorie"]),
            "dimensions_standard": normaliser_espaces(r["dimensions_standard"]),
            "source": normaliser_espaces(r["source"]), "catalogue": "referentiel",
            "fournisseur": normaliser_espaces(r["fournisseur"]), "fournisseur_source": texte_brut(r["fournisseur"]),
            "ligne_source": ligne,
        }
        for champ in CHAMPS_NUMERIQUES:
            produit[champ] = _nombre(r[champ], champ, fichier, "produits", ref, ligne, journal)
        achat, coef, vente = produit["prix_achat_ht"], produit["coef_marge"], produit["prix_vente_ht"]
        if None not in (achat, coef, vente) and abs(round(achat * coef, 2) - vente) > 0.01:
            journal.ajouter(fichier, "prix de vente différent de prix d'achat × coefficient", "a_verifier",
                            ligne=ligne, table="produits", id_cible=ref, champ="prix_vente_ht",
                            brute=r["prix_vente_ht"])
        lignes.append(produit)
    return pd.DataFrame(lignes)


def extraire_tarifs_perso(path_devis, journal: JournalAnomalies) -> pd.DataFrame:
    """Onglet « tarifs perso » du suivi : les 8 produits de Bruno (catalogue « bruno »)."""
    fichier = path_devis.name
    brut = lire_onglet(path_devis, "tarifs perso", 2, COLONNES_TARIFS_PERSO)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["ref"]):
            continue
        ref = normaliser_espaces(r["ref"])
        produit = {
            "ref": ref, "nom": normaliser_espaces(r["nom"]), "categorie": None, "dimensions_standard": None,
            "source": "Onglet « tarifs perso » du suivi des devis", "catalogue": "bruno",
            "fournisseur": nom_fournisseur_bruno(r["fournisseur"]), "fournisseur_source": texte_brut(r["fournisseur"]),
            "ligne_source": ligne,
            "prix_vente_ht_source": texte_brut(r["prix_vente_ht"]),
        }
        for champ in CHAMPS_NUMERIQUES:
            brute = r[champ] if champ in ("prix_achat_ht", "prix_vente_ht") else None
            produit[champ] = _nombre(brute, champ, fichier, "produits", ref, ligne, journal)
        if produit["fournisseur"] != produit["fournisseur_source"]:
            journal.ajouter(fichier, "note retirée du nom du fournisseur", "corrigee", ligne=ligne,
                            table="produits", id_cible=ref, champ="fournisseur", brute=r["fournisseur"])
        lignes.append(produit)
    return pd.DataFrame(lignes)


def extraire_regles(path, journal: JournalAnomalies) -> pd.DataFrame:
    fichier = path.name
    brut = lire_onglet(path, "Regles_RGE_2026", 1, COLONNES_REGLES)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["id"]):
            continue
        code = normaliser_espaces(r["id"])
        type_regle = TYPES_REGLE.get(code.split("-")[0])
        if type_regle is None:
            journal.ajouter(fichier, "type de règle non reconnu (préfixe du code)", "a_verifier", ligne=ligne,
                            table="regles", id_cible=code, champ="type", brute=code)
        regle = {
            "id": code, "type": type_regle, "libelle": normaliser_espaces(r["libelle"]),
            "condition": normaliser_espaces(r["condition"]), "seuil": normaliser_espaces(r["seuil"]),
            "taux_tva": _pourcentage(r["taux_tva"], "taux_tva", fichier, "regles", code, ligne, journal),
            "majoration_pct": _pourcentage(r["majoration_pct"], "majoration_pct", fichier, "regles", code, ligne,
                                           journal),
            "mention_obligatoire": normaliser_espaces(r["mention_obligatoire"]),
            "source": normaliser_espaces(r["source"]),
            "age_min_logement": None,       # rempli par P2 (contrat §3)
            "travaux_energetiques": None,   # rempli par P2 (contrat §3)
        }
        if type_regle == "MAJORATION" and regle["taux_tva"] is not None:
            journal.ajouter(fichier, "règle de majoration portant un taux de TVA", "a_verifier", ligne=ligne,
                            table="regles", id_cible=code, champ="taux_tva", brute=r["taux_tva"])
        lignes.append(regle)
    return pd.DataFrame(lignes)


def extraire_accords(path, journal: JournalAnomalies) -> pd.DataFrame:
    fichier = path.name
    brut = lire_onglet(path, "Accords_Fournisseurs", 1, COLONNES_ACCORDS)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["fournisseur"]):
            continue
        fournisseur = normaliser_espaces(r["fournisseur"])
        actif = parse_oui_non(r["actif"])
        if actif is None:
            journal.ajouter(fichier, "accord actif : valeur non reconnue", "a_verifier", ligne=ligne,
                            table="accords", id_cible=fournisseur, champ="actif", brute=r["actif"])
        date_fin = parse_date(r["date_fin"])
        if date_fin is None and not est_vide(r["date_fin"]):
            journal.ajouter(fichier, "date de fin d'accord illisible", "a_verifier", ligne=ligne,
                            table="accords", id_cible=fournisseur, champ="date_fin", brute=r["date_fin"])
        lignes.append({
            "fournisseur": fournisseur, "actif": actif,
            "remise_pct": _pourcentage(r["remise_pct"], "remise_pct", fichier, "accords", fournisseur, ligne, journal),
            "date_fin": None if date_fin is None else date_fin.isoformat(),
            "note": normaliser_espaces(r["note"]),
        })
    return pd.DataFrame(lignes)


def extraire(path_referentiel, path_devis, journal: JournalAnomalies) -> dict[str, pd.DataFrame]:
    produits = pd.DataFrame(extraire_produits(path_referentiel, journal).to_dict("records")
                            + extraire_tarifs_perso(path_devis, journal).to_dict("records"))
    doublons = produits[produits["ref"].duplicated(keep=False)]
    if not doublons.empty:
        raise ValueError(f"références produit en double : {sorted(set(doublons['ref']))}")
    return {"produits": produits,
            "regles": extraire_regles(path_referentiel, journal),
            "accords": extraire_accords(path_referentiel, journal)}


def main() -> None:
    journal = JournalAnomalies()
    tables = extraire(trouver_fichier("referentiel"), trouver_fichier("devis"), journal)
    for nom, table in tables.items():
        print(f"{nom} : {len(table)} lignes")
    print(journal.dataframe().groupby(["action", "probleme"]).size().to_string())


if __name__ == "__main__":
    main()
