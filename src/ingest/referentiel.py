"""Ingestion du référentiel (produits, règles RGE/TVA, accords fournisseurs),
de l'onglet « tarifs perso » du suivi des devis, et du fichier d'alias fournisseurs.

Les noms de fournisseurs rencontrés hors référentiel (compta, tarifs perso) ne sont
jamais rattachés automatiquement : ils sont listés dans
data/manual/fournisseur_alias.csv, que l'on remplit à la main (colonne
« fournisseur » = nom exact d'un fournisseur du référentiel).

Usage seul : python -m src.ingest.referentiel
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .common import MANUAL_DIR, JournalAnomalies, lire_onglet, trouver_fichier
from .normalize import (
    cle_texte,
    est_vide,
    normaliser_espaces,
    parse_date,
    parse_nombre_fr,
    parse_oui_non,
    parse_taux_pct,
    texte_brut,
)

SOURCE = "referentiel"

COLONNES_PRODUITS = {
    "Ref_Produit": "ref", "Categorie": "categorie", "Fournisseur": "fournisseur", "Designation": "designation",
    "Dimensions_Standard": "dimensions", "Prix_Achat_HT": "prix_achat_ht", "Coefficient_Marge": "coef_marge",
    "Prix_Vente_Base_HT": "prix_vente_ht", "Temps_Pose_Heures": "temps_pose_h",
    "Taux_Horaire_Pose_HT": "taux_horaire_ht", "Coef_Uw_Thermique": "uw", "Source_Catalogue": "source_catalogue",
}
COLONNES_REGLES = {
    "Code_Regle": "code_regle", "Categorie_Regle": "categorie", "Condition_Declenchement": "condition_declenchement",
    "Seuil_Technique_Uw": "seuil_technique", "Taux_TVA_Applicable": "taux_tva",
    "Majoration_Temps_Pose_Pct": "taux_majoration_pose", "Mention_Obligatoire_Devis": "mention_obligatoire",
    "Source_Reglementaire": "source_reglementaire",
}
COLONNES_ACCORDS = {
    "Fournisseur": "fournisseur", "Accord_Actif": "actif", "Remise_Negociee_Pct": "taux_remise",
    "Date_Fin_Accord": "date_fin", "Note": "note",
}
COLONNES_TARIFS_PERSO = {
    "réf": "ref", "désignation": "designation", "prix achat HT": "prix_achat_ht", "prix vente": "prix_vente_ht",
    "fournisseur": "fournisseur", "MAJ": "maj",
}
CHAMPS_NUMERIQUES = ("prix_achat_ht", "coef_marge", "prix_vente_ht", "temps_pose_h", "taux_horaire_ht", "uw")
ARRONDIS = {"prix_achat_ht": 2, "prix_vente_ht": 2, "taux_horaire_ht": 2, "coef_marge": 3, "temps_pose_h": 2, "uw": 2}

COLONNES_ALIAS = ["alias", "fournisseur", "vu_dans"]
FICHIER_ALIAS = "fournisseur_alias.csv"


def _nombre(brute, champ: str, source: str, ligne: int, log: JournalAnomalies) -> float | None:
    valeur = parse_nombre_fr(brute)
    if valeur is None:
        if not est_vide(brute):
            log.ajouter(source, "ambigu", "Valeur numérique illisible", ligne=ligne, champ=champ,
                        brute=brute, a_trancher=True)
        return None
    valeur = round(valeur, ARRONDIS.get(champ, 4))
    if isinstance(brute, str) and "~" in brute:
        log.ajouter(source, "ambigu", "Prix approximatif (« ~ »)", ligne=ligne, champ=champ,
                    brute=brute, retenue=valeur, a_trancher=True)
    elif isinstance(brute, str):
        log.ajouter(source, "correction", "Texte converti en nombre", ligne=ligne, champ=champ,
                    brute=brute, retenue=valeur)
    return valeur


def _taux(brute, champ: str, ligne: int, log: JournalAnomalies) -> float | None:
    valeur = parse_taux_pct(brute)
    if valeur is None:
        if not est_vide(brute):
            log.ajouter(SOURCE, "ambigu", "Taux illisible", ligne=ligne, champ=champ, brute=brute, a_trancher=True)
        return None
    log.ajouter(SOURCE, "correction", "Pourcentage converti en fraction", ligne=ligne, champ=champ,
                brute=brute, retenue=valeur)
    return valeur


def extraire_produits(path, log: JournalAnomalies) -> pd.DataFrame:
    brut = lire_onglet(path, "Grille_Tarifs_Fournisseurs", 1, COLONNES_PRODUITS)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["ref"]):
            continue
        produit = {
            "ref": normaliser_espaces(r["ref"]),
            "origine": "referentiel",
            "designation": normaliser_espaces(r["designation"]),
            "categorie": normaliser_espaces(r["categorie"]),
            "fournisseur_nom": normaliser_espaces(r["fournisseur"]),
            "fournisseur_source": texte_brut(r["fournisseur"]),
            "dimensions": normaliser_espaces(r["dimensions"]),
            "maj_tarif_source": None,
            "source_catalogue": normaliser_espaces(r["source_catalogue"]),
        }
        for champ in CHAMPS_NUMERIQUES:
            produit[champ] = _nombre(r[champ], champ, SOURCE, ligne, log)
            produit[f"{champ}_source"] = texte_brut(r[champ])
        if produit["uw"] is None:
            log.ajouter(SOURCE, "valeur_manquante", "Coefficient Uw absent", ligne=ligne, champ="uw",
                        retenue=produit["ref"])
        achat, coef, vente = produit["prix_achat_ht"], produit["coef_marge"], produit["prix_vente_ht"]
        if None not in (achat, coef, vente) and abs(round(achat * coef, 2) - vente) > 0.01:
            log.ajouter(SOURCE, "incoherence", "Prix de vente différent de achat × coefficient", ligne=ligne,
                        champ="prix_vente_ht", brute=r["prix_vente_ht"], retenue=round(achat * coef, 2),
                        a_trancher=True)
        lignes.append(produit)
    return pd.DataFrame(lignes)


def extraire_tarifs_perso(path_devis, log: JournalAnomalies) -> pd.DataFrame:
    """Onglet « tarifs perso » du suivi des devis : les 8 produits cités dans les devis."""
    source = "tarifs_perso"
    brut = lire_onglet(path_devis, "tarifs perso", 2, COLONNES_TARIFS_PERSO)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["ref"]):
            continue
        produit = {
            "ref": normaliser_espaces(r["ref"]),
            "origine": "tarifs_perso",
            "designation": normaliser_espaces(r["designation"]),
            "categorie": None,
            "fournisseur_nom": None,  # jamais deviné : passe par le fichier d'alias
            "fournisseur_source": texte_brut(r["fournisseur"]),
            "dimensions": None,
            "maj_tarif_source": texte_brut(r["maj"]),
            "source_catalogue": "Onglet « tarifs perso » du suivi des devis",
        }
        for champ in CHAMPS_NUMERIQUES:
            brute = r[champ] if champ in ("prix_achat_ht", "prix_vente_ht") else None
            produit[champ] = _nombre(brute, champ, source, ligne, log)
            produit[f"{champ}_source"] = texte_brut(brute)
        if cle_texte(r["maj"]) in (None, "?"):
            log.ajouter(source, "valeur_manquante", "Date de mise à jour du tarif inconnue", ligne=ligne,
                        champ="MAJ", brute=r["maj"], retenue=produit["ref"])
        lignes.append(produit)
    return pd.DataFrame(lignes)


def extraire_regles(path, log: JournalAnomalies) -> pd.DataFrame:
    brut = lire_onglet(path, "Regles_RGE_2026", 1, COLONNES_REGLES)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["code_regle"]):
            continue
        code = normaliser_espaces(r["code_regle"])
        regle = {
            "code_regle": code,
            "categorie": normaliser_espaces(r["categorie"]),
            "condition_declenchement": normaliser_espaces(r["condition_declenchement"]),
            "seuil_technique": normaliser_espaces(r["seuil_technique"]),
            "taux_tva": _taux(r["taux_tva"], "taux_tva", ligne, log),
            "taux_tva_source": texte_brut(r["taux_tva"]),
            "taux_majoration_pose": _taux(r["taux_majoration_pose"], "taux_majoration_pose", ligne, log),
            "taux_majoration_pose_source": texte_brut(r["taux_majoration_pose"]),
            "mention_obligatoire": normaliser_espaces(r["mention_obligatoire"]),
            "source_reglementaire": normaliser_espaces(r["source_reglementaire"]),
        }
        if code.startswith("MAJ-") and regle["taux_tva"] is not None:
            log.ajouter(SOURCE, "ambigu", "Règle de majoration portant un taux de TVA", ligne=ligne,
                        champ="taux_tva", brute=r["taux_tva"], retenue=code, a_trancher=True)
        lignes.append(regle)
    return pd.DataFrame(lignes)


def extraire_accords(path, log: JournalAnomalies) -> pd.DataFrame:
    brut = lire_onglet(path, "Accords_Fournisseurs", 1, COLONNES_ACCORDS)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if est_vide(r["fournisseur"]):
            continue
        actif = parse_oui_non(r["actif"])
        if actif is None:
            log.ajouter(SOURCE, "ambigu", "Accord actif : valeur non reconnue", ligne=ligne, champ="actif",
                        brute=r["actif"], a_trancher=True)
        date_fin = parse_date(r["date_fin"])
        if date_fin is None and not est_vide(r["date_fin"]):
            log.ajouter(SOURCE, "ambigu", "Date de fin d'accord illisible", ligne=ligne, champ="date_fin",
                        brute=r["date_fin"], a_trancher=True)
        note = normaliser_espaces(r["note"])
        if note and "demo" in (cle_texte(note) or ""):
            log.ajouter(SOURCE, "ambigu", "Accord marqué « données de démo » à remplacer", ligne=ligne,
                        champ="note", brute=note, retenue=normaliser_espaces(r["fournisseur"]), a_trancher=True)
        lignes.append({
            "fournisseur_nom": normaliser_espaces(r["fournisseur"]),
            "actif": actif,
            "actif_source": texte_brut(r["actif"]),
            "taux_remise": _taux(r["taux_remise"], "taux_remise", ligne, log),
            "taux_remise_source": texte_brut(r["taux_remise"]),
            "date_fin": None if date_fin is None else date_fin.isoformat(),
            "date_fin_source": texte_brut(r["date_fin"]),
            "note": note,
        })
    accords = pd.DataFrame(lignes)
    accords.insert(0, "accord_id", range(1, len(accords) + 1))
    return accords


def construire_fournisseurs(produits: pd.DataFrame, accords: pd.DataFrame) -> pd.DataFrame:
    noms = set(produits["fournisseur_nom"].dropna()) | set(accords["fournisseur_nom"].dropna())
    noms = sorted(noms, key=lambda n: cle_texte(n))
    return pd.DataFrame({"fournisseur_id": range(1, len(noms) + 1), "nom": noms})


def extraire(path_referentiel, path_devis, log: JournalAnomalies) -> dict[str, pd.DataFrame]:
    produits_ref = extraire_produits(path_referentiel, log)
    produits_perso = extraire_tarifs_perso(path_devis, log)
    produits = pd.DataFrame(produits_ref.to_dict("records") + produits_perso.to_dict("records"))
    doublons = produits[produits["ref"].duplicated(keep=False)]
    if not doublons.empty:
        raise ValueError(f"références produit en double : {sorted(set(doublons['ref']))}")
    produits.insert(0, "produit_id", range(1, len(produits) + 1))
    regles = extraire_regles(path_referentiel, log)
    accords = extraire_accords(path_referentiel, log)
    fournisseurs = construire_fournisseurs(produits, accords)
    return {"fournisseurs": fournisseurs, "produits": produits, "regles": regles, "accords": accords}


# ---------------------------------------------------------------------------
# Alias fournisseurs (fichier rempli à la main)
# ---------------------------------------------------------------------------

def lire_ou_creer_alias(alias_vus: dict[str, set[str]], chemin: Path) -> pd.DataFrame:
    """Lit data/manual/fournisseur_alias.csv ; le crée ou y ajoute les alias nouveaux.

    Les lignes déjà présentes ne sont jamais modifiées : seules des lignes sont
    ajoutées, avec la colonne « fournisseur » vide.
    """
    if chemin.exists():
        existant = pd.read_csv(chemin, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
        manquantes = set(COLONNES_ALIAS) - set(existant.columns)
        if manquantes:
            raise ValueError(f"{chemin} : colonnes absentes {sorted(manquantes)}")
        existant = existant[COLONNES_ALIAS]
    else:
        existant = pd.DataFrame(columns=COLONNES_ALIAS)
    connus = set(existant["alias"])
    nouveaux = [{"alias": a, "fournisseur": "", "vu_dans": ", ".join(sorted(s))}
                for a, s in sorted(alias_vus.items()) if a not in connus]
    if nouveaux or not chemin.exists():
        complet = pd.concat([existant, pd.DataFrame(nouveaux, columns=COLONNES_ALIAS)], ignore_index=True)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        complet.to_csv(chemin, sep=";", index=False, encoding="utf-8-sig", lineterminator="\n")
        return complet
    return existant


def resoudre_alias(alias_csv: pd.DataFrame, alias_vus: dict[str, set[str]], fournisseurs: pd.DataFrame,
                   log: JournalAnomalies) -> pd.DataFrame:
    """Construit la table fournisseur_alias (fournisseur_id NULL tant que non rempli)."""
    par_cle = {cle_texte(n): i for n, i in zip(fournisseurs["nom"], fournisseurs["fournisseur_id"])}
    lignes = []
    for _, r in alias_csv.iterrows():
        alias = r["alias"]
        nom = normaliser_espaces(r["fournisseur"])
        fournisseur_id = None
        if nom is None:
            log.ajouter(SOURCE, "valeur_manquante", f"Alias fournisseur à rattacher dans data/manual/{FICHIER_ALIAS}",
                        champ="fournisseur_alias", brute=alias, a_trancher=True)
        elif cle_texte(nom) in par_cle:
            fournisseur_id = par_cle[cle_texte(nom)]
        else:
            log.ajouter(SOURCE, "incoherence", f"Fournisseur inconnu du référentiel dans {FICHIER_ALIAS}",
                        champ="fournisseur_alias", brute=f"{alias} -> {nom}", a_trancher=True)
        vu_dans = ", ".join(sorted(alias_vus.get(alias, set()))) or r["vu_dans"] or "fichier manuel"
        lignes.append({"alias": alias, "fournisseur_id": fournisseur_id, "vu_dans": vu_dans})
    table = pd.DataFrame(lignes, columns=["alias", "fournisseur_id", "vu_dans"])
    table["fournisseur_id"] = table["fournisseur_id"].astype("Int64")
    return table


def main() -> None:
    log = JournalAnomalies()
    tables = extraire(trouver_fichier("referentiel"), trouver_fichier("devis"), log)
    for nom, table in tables.items():
        print(f"{nom} : {len(table)} lignes")
    print(log.dataframe().groupby(["source", "description"]).size().to_string())
    print(f"(fichier d'alias attendu : {MANUAL_DIR / FICHIER_ALIAS})")


if __name__ == "__main__":
    main()
