"""CSV propres pour le graphe (contrat §1 et §3) et table SQL produits_alias (§2).

Écrit dans data/clean/graphe/ :
  * produits.csv     : 22 produits (14 du référentiel, 8 de Bruno), colonne catalogue
                       « referentiel » ou « bruno » ; fournisseur_id sert à la relation FOURNIT ;
  * fournisseurs.csv : 6 du référentiel + 3 de Bruno (FenêtrAlu, Kpro, Menuiz'Ouest) ;
  * regles.csv       : 9 règles (types RGE, TVA, MAJORATION) ;
  * accords.csv      : 5 accords, ids ACC-<FOURNISSEUR> ; fournisseur_id sert à ACCORDE.

Le lien Kpro / K-Line n'est pas supposé (contrat §1) : ce sont deux fournisseurs distincts.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .common import JournalAnomalies
from .normalize import cle_reference, est_vide, sans_accents

COLONNES = {
    "produits": ["ref", "nom", "categorie", "dimensions_standard", "prix_achat_ht", "coef_marge", "prix_vente_ht",
                 "temps_pose_h", "taux_horaire_pose_ht", "coef_thermique", "source", "catalogue", "fournisseur_id"],
    "fournisseurs": ["id", "nom", "catalogue"],
    "regles": ["id", "type", "libelle", "condition", "seuil", "taux_tva", "majoration_pct", "mention_obligatoire",
               "source", "age_min_logement", "travaux_energetiques"],
    "accords": ["id", "fournisseur_id", "actif", "remise_pct", "date_fin", "note"],
}
# Les produits « bruno » n'ont que ref, nom, prix et fournisseur (contrat §3).
CHAMPS_BRUNO = {"ref", "nom", "categorie", "prix_achat_ht", "prix_vente_ht", "catalogue", "fournisseur_id"}

# Catégorie des produits de Bruno (contrat §3, nœud Categorie) : libellés du référentiel,
# sauf « Volets Battants », catégorie nouvelle, que le référentiel n'a pas.
CATEGORIES_BRUNO = {
    "FEN-PVC-2V": "Fenêtres PVC",
    "PF-PVC": "Fenêtres PVC",
    "FEN-ALU-1V": "Fenêtres Alu",
    "FEN-BOIS-2V": "Fenêtres Bois",
    "BAIE-ALU-240": "Baies Vitrées",
    "PE-ALU": "Portes d'entrée",
    "VR-ELEC": "Volets Roulants",
    "VB-BOIS": "Volets Battants",
}


def id_fournisseur(nom: str) -> str:
    """Nom en majuscules, sans accents, espaces ni ponctuation : 'Somfy / Bubendorff' -> 'SOMFYBUBENDORFF'."""
    return re.sub(r"[^A-Z0-9]", "", sans_accents(nom).upper())


def id_accord(nom_fournisseur: str) -> str:
    """'K-Line' -> 'ACC-KLINE' (contrat §1)."""
    return f"ACC-{id_fournisseur(nom_fournisseur)}"


def _nom_affiche(variantes: list[str]) -> str:
    """Parmi 'kpro', 'Kpro'… préfère une forme qui commence par une majuscule, puis la plus fréquente."""
    candidates = [v for v in variantes if v[:1].isupper()] or variantes
    return sorted(set(candidates), key=lambda v: (-candidates.count(v), v))[0]


def construire_fournisseurs(produits: pd.DataFrame, accords: pd.DataFrame) -> pd.DataFrame:
    noms: dict[str, tuple[list[str], str]] = {}
    for nom, catalogue in list(zip(produits["fournisseur"], produits["catalogue"])) + \
            [(n, "referentiel") for n in accords["fournisseur"]]:
        if est_vide(nom):
            continue
        variantes, _ = noms.setdefault(id_fournisseur(nom), ([], catalogue))
        variantes.append(nom)
    lignes = [{"id": i, "nom": _nom_affiche(v), "catalogue": c} for i, (v, c) in noms.items()]
    return pd.DataFrame(lignes, columns=COLONNES["fournisseurs"]).sort_values("id", ignore_index=True)


def construire(ref: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    produits = ref["produits"].copy()
    produits["fournisseur_id"] = produits["fournisseur"].map(lambda n: None if est_vide(n) else id_fournisseur(n))
    bruno = produits["catalogue"] == "bruno"
    for colonne in set(COLONNES["produits"]) - CHAMPS_BRUNO:
        produits.loc[bruno, colonne] = None
    sans_categorie = sorted(set(produits.loc[bruno, "ref"]) - set(CATEGORIES_BRUNO))
    if sans_categorie:
        raise ValueError(f"produits de Bruno sans catégorie dans CATEGORIES_BRUNO : {sans_categorie}")
    produits.loc[bruno, "categorie"] = produits.loc[bruno, "ref"].map(CATEGORIES_BRUNO)

    accords = ref["accords"].copy()
    accords["id"] = accords["fournisseur"].map(id_accord)
    accords["fournisseur_id"] = accords["fournisseur"].map(id_fournisseur)

    return {
        "produits": produits[COLONNES["produits"]],
        "fournisseurs": construire_fournisseurs(ref["produits"], ref["accords"]),
        "regles": ref["regles"][COLONNES["regles"]],
        "accords": accords[COLONNES["accords"]],
    }


def texte_csv(valeur) -> str:
    """Nombres sans zéros inutiles (1470, 5.5), booléens en true/false, vide pour NULL."""
    if est_vide(valeur):
        return ""
    if isinstance(valeur, bool):
        return "true" if valeur else "false"
    if isinstance(valeur, float):
        return f"{valeur:.4f}".rstrip("0").rstrip(".")
    return str(valeur)


def ecrire(tables: dict[str, pd.DataFrame], dossier: Path) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    for ancien in dossier.glob("*.csv"):
        ancien.unlink()
    for nom, table in tables.items():
        texte = table.astype(object).map(texte_csv)
        texte.to_csv(dossier / f"{nom}.csv", index=False, encoding="utf-8", lineterminator="\n")


# ---------------------------------------------------------------------------
# produits_alias (SQL)
# ---------------------------------------------------------------------------

PRIORITE_SOURCES = ("tarifs_perso", "suivi", "devis_pdf", "facture")


def construire_produits_alias(produits: pd.DataFrame, ecritures: list[tuple[str, str, int | None, str]],
                              journal: JournalAnomalies) -> pd.DataFrame:
    """Toutes les écritures des références de Bruno -> produit_ref.

    Les écritures de l'onglet « tarifs perso » (réf et désignation) portent les prix.
    ecritures : (alias, source, ligne_source, fichier) rencontrés ailleurs (suivi, PDF…) ;
    une écriture est rattachée si elle égale une réf ou une désignation de Bruno, à la casse,
    aux accents, aux espaces et à la ponctuation près (« FEN PVC 2V » = « FEN-PVC-2V »).
    Sinon elle est signalée, jamais devinée.
    """
    bruno = produits[produits["catalogue"] == "bruno"]
    lignes: dict[str, dict] = {}
    par_cle: dict[str, str] = {}
    for _, p in bruno.iterrows():
        for alias in (p["ref"], p["nom"]):
            lignes[alias] = {"alias": alias, "source": "tarifs_perso", "produit_ref": p["ref"],
                             "prix_achat_ht": p["prix_achat_ht"], "prix_vente_ht": p["prix_vente_ht"],
                             "prix_vente_ht_source": p.get("prix_vente_ht_source")}
            par_cle[cle_reference(alias)] = p["ref"]

    for alias, source, ligne, fichier in ecritures:
        if est_vide(alias) or alias in lignes:
            continue
        ref = par_cle.get(cle_reference(alias))
        if ref is None:
            journal.ajouter(fichier, "écriture de produit non rattachée à une réf de Bruno", "a_verifier",
                            ligne=ligne, table="produits_alias", champ="alias", brute=alias)
            continue
        lignes[alias] = {"alias": alias, "source": source, "produit_ref": ref, "prix_achat_ht": None,
                         "prix_vente_ht": None, "prix_vente_ht_source": None}

    table = pd.DataFrame(list(lignes.values()),
                         columns=["alias", "source", "produit_ref", "prix_achat_ht", "prix_vente_ht",
                                  "prix_vente_ht_source"])
    table["_ordre"] = table["source"].map(PRIORITE_SOURCES.index)
    return table.sort_values(["_ordre", "produit_ref", "alias"]).drop(columns="_ordre").reset_index(drop=True)
