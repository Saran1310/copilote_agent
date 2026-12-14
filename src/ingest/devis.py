"""Ingestion du suivi des devis (onglet « suivi devis 2026 (vrai) »).

Produit deux tables au niveau « source » (les identifiants client, chantier et
produit sont résolus ensuite par run_all) :
  * devis : une ligne par ligne Excel non vide, doublons compris (doublon_de) ;
  * ouvrages : la colonne « objet » éclatée, un ouvrage par ligne.

Usage seul : python -m src.ingest.devis
"""

from __future__ import annotations

import re

import pandas as pd

from .common import JournalAnomalies, lire_onglet, trouver_fichier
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

SOURCE = "devis"
ONGLET = "suivi devis 2026 (vrai)"
LIGNE_ENTETE = 2
COLONNES = {
    "N°": "numero", "date": "date", "client": "client", "ville": "ville", "objet": "objet",
    "montant": "montant", "TVA?": "tva", "statut": "statut", "relance": "relance", "remarque": "remarque",
}

# Colonnes qui doivent être identiques pour parler de doublon exact.
CLE_DOUBLON = ["numero", "date_devis", "client_cle", "ville_cle", "objet_cle", "montant_ht", "taux_tva", "statut"]


def _normaliser_date(brute, ligne: int, log: JournalAnomalies):
    jour = parse_date(brute)
    if jour is None:
        if est_vide(brute):
            log.ajouter(SOURCE, "valeur_manquante", "Date absente", ligne=ligne, champ="date", a_trancher=True)
        else:
            log.ajouter(SOURCE, "ambigu", "Date illisible", ligne=ligne, champ="date", brute=brute, a_trancher=True)
        return None
    forme = format_date(brute)
    iso = jour.isoformat()
    if forme == "excel":
        if date_inversion_possible(jour):
            log.ajouter(SOURCE, "ambigu", "Date Excel : jour et mois peut-être inversés", ligne=ligne,
                        champ="date", brute=brute, retenue=iso, a_trancher=True)
    elif forme == "nn/nn":
        log.ajouter(SOURCE, "correction", "Date sans année : 2026 ajoutée (ordre jour/mois)", ligne=ligne,
                    champ="date", brute=brute, retenue=iso)
    elif forme == "nn-nn-nn":
        log.ajouter(SOURCE, "correction", "Date jj-mm-aa convertie en ISO", ligne=ligne,
                    champ="date", brute=brute, retenue=iso)
    else:
        log.ajouter(SOURCE, "correction", "Date texte convertie en ISO", ligne=ligne,
                    champ="date", brute=brute, retenue=iso)
    return iso


def _normaliser_tva(brute, ligne: int, log: JournalAnomalies):
    taux, rge = parse_tva(brute)
    if taux is None:
        if est_vide(brute):
            log.ajouter(SOURCE, "valeur_manquante", "TVA non renseignée (laissée à NULL)", ligne=ligne,
                        champ="tva", a_trancher=True)
        else:
            log.ajouter(SOURCE, "valeur_manquante", "TVA illisible ou « ? » (laissée à NULL)", ligne=ligne,
                        champ="tva", brute=brute, a_trancher=True)
        return None, None
    if taux not in TAUX_TVA_VALIDES:
        log.ajouter(SOURCE, "incoherence", "Taux de TVA hors 5,5 / 10 / 20 %", ligne=ligne, champ="tva",
                    brute=brute, retenue=taux, a_trancher=True)
    if taux == 0.055 and not rge:
        log.ajouter(SOURCE, "ambigu", "TVA 5,5 % sans mention RGE", ligne=ligne, champ="tva",
                    brute=brute, retenue=taux, a_trancher=True)
    if isinstance(brute, str):
        log.ajouter(SOURCE, "correction", "TVA texte convertie en taux (fraction)", ligne=ligne, champ="tva",
                    brute=brute, retenue=taux)
    return taux, rge


def _normaliser_statut_et_relances(statut_brut, relance_brute, ligne: int, log: JournalAnomalies):
    statut, relances_statut = normaliser_statut(statut_brut)
    if est_vide(statut_brut):
        log.ajouter(SOURCE, "valeur_manquante", "Statut vide (inconnu)", ligne=ligne, champ="statut",
                    retenue=statut, a_trancher=True)
    elif cle_texte(statut_brut) == "ok":
        log.ajouter(SOURCE, "ambigu", "Statut « ok » interprété comme signé", ligne=ligne, champ="statut",
                    brute=statut_brut, retenue=statut, a_trancher=True)
    elif statut == "inconnu":
        log.ajouter(SOURCE, "ambigu", "Statut non reconnu (inconnu)", ligne=ligne, champ="statut",
                    brute=statut_brut, retenue=statut, a_trancher=True)
    elif statut_brut != statut:
        log.ajouter(SOURCE, "correction", "Statut normalisé", ligne=ligne, champ="statut",
                    brute=statut_brut, retenue=statut)

    relances_colonne = parse_relances(relance_brute)
    if relances_colonne is None:
        log.ajouter(SOURCE, "ambigu", "Valeur de relance non reconnue", ligne=ligne, champ="relance",
                    brute=relance_brute, a_trancher=True)
    elif cle_texte(relance_brute) in ("x", "oui"):
        log.ajouter(SOURCE, "correction", "Relance « x » / « oui » comptée comme 1", ligne=ligne,
                    champ="relance", brute=relance_brute, retenue=relances_colonne)

    if relances_statut is None:
        return statut, relances_colonne
    if not est_vide(relance_brute) and relances_colonne != relances_statut:
        log.ajouter(SOURCE, "incoherence", "Nombre de relances différent entre statut et colonne relance",
                    ligne=ligne, champ="relance", brute=f"statut={statut_brut} ; relance={relance_brute}",
                    retenue=relances_statut, a_trancher=True)
    return statut, relances_statut


def marquer_doublons(devis: pd.DataFrame, log: JournalAnomalies | None = None) -> pd.DataFrame:
    """Renseigne doublon_de : chaque doublon exact pointe vers la première ligne du groupe.

    Aucune ligne n'est supprimée. Les colonnes de CLE_DOUBLON doivent exister.
    """
    devis = devis.copy()
    devis["doublon_de"] = pd.NA
    cle = devis[CLE_DOUBLON].astype(str)  # NaN -> 'nan' : deux valeurs absentes sont égales
    groupes: dict[tuple, list[int]] = {}
    for idx, valeurs in zip(devis.index, cle.itertuples(index=False, name=None)):
        groupes.setdefault(valeurs, []).append(idx)
    for indices in groupes.values():
        if len(indices) < 2:
            continue
        reference = devis.loc[indices[0]]
        for idx in indices[1:]:
            devis.loc[idx, "doublon_de"] = reference["devis_id"]
            if log is not None:
                differences = [c for c in ("relance_source", "remarque")
                               if texte_brut(devis.loc[idx, c]) != texte_brut(reference[c])]
                detail = f" (diffère seulement par : {', '.join(differences)})" if differences else ""
                log.ajouter(SOURCE, "doublon", "Doublon exact conservé et marqué" + detail,
                            ligne=devis.loc[idx, "ligne_source"], champ="numero",
                            brute=devis.loc[idx, "numero_source"],
                            retenue=f"doublon de la ligne {reference['ligne_source']}")
    return devis


def signaler_doublons_possibles(devis: pd.DataFrame, log: JournalAnomalies) -> None:
    """Même client, même objet, même montant mais numéros différents : à vérifier à la main."""
    references = devis[devis["doublon_de"].isna()]
    couvertes: set[int] = set()  # lignes déjà rattachées à un doublon exact ou possible
    for _, groupe in references.groupby(["client_cle", "objet_cle", "montant_ht"], dropna=True):
        if groupe["numero"].nunique() < 2:
            continue
        lignes = groupe["ligne_source"].tolist()
        couvertes.update(lignes)
        for _, ligne in groupe.iterrows():
            autres = ", ".join(str(x) for x in lignes if x != ligne["ligne_source"])
            log.ajouter(SOURCE, "doublon", "Doublon possible : même client, objet et montant",
                        ligne=ligne["ligne_source"], champ="numero", brute=ligne["numero_source"],
                        retenue=f"à comparer avec la ligne {autres}", a_trancher=True)

    est_doublon = devis["doublon_de"].notna()
    est_reference = devis["devis_id"].isin(devis.loc[est_doublon, "doublon_de"])
    couvertes.update(devis.loc[est_doublon | est_reference, "ligne_source"])
    for _, ligne in devis.iterrows():
        if cle_texte(ligne["remarque"]) != "doublon ?" or ligne["ligne_source"] in couvertes:
            continue
        log.ajouter(SOURCE, "ambigu", "Remarque « doublon ? » sans ligne semblable trouvée",
                    ligne=ligne["ligne_source"], champ="remarque", brute=ligne["remarque"], a_trancher=True)


def verifier_numerotation(devis: pd.DataFrame, log: JournalAnomalies) -> None:
    """Trous dans la séquence et numéros réutilisés pour des contenus différents."""
    references = devis[devis["doublon_de"].isna()]
    numeros = references["numero"].str.extract(r"^D(\d{4})-(\d+)$").dropna()
    for annee, groupe in numeros.groupby(0):
        valeurs = sorted(set(int(n) for n in groupe[1]))
        manquants = sorted(set(range(1, valeurs[-1] + 1)) - set(valeurs))
        for n in manquants:
            log.ajouter(SOURCE, "incoherence", "Numéro absent de la séquence", champ="numero",
                        retenue=f"D{annee}-{n:03d}", a_trancher=True)
    for numero, groupe in references.groupby("numero"):
        if len(groupe) > 1:
            for _, ligne in groupe.iterrows():
                log.ajouter(SOURCE, "incoherence", "Même numéro pour des devis différents", ligne=ligne["ligne_source"],
                            champ="numero", brute=ligne["numero_source"], retenue=numero, a_trancher=True)


def extraire(path, log: JournalAnomalies) -> tuple[pd.DataFrame, pd.DataFrame]:
    brut = lire_onglet(path, ONGLET, LIGNE_ENTETE, COLONNES)
    lignes, ouvrages = [], []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        if all(est_vide(r[c]) for c in COLONNES.values()):
            log.ajouter(SOURCE, "valeur_manquante", "Ligne vide ignorée", ligne=ligne)
            continue

        numero = normaliser_numero(r["numero"])
        if numero is None:
            numero = normaliser_espaces(r["numero"]) or f"SANS-NUMERO-L{ligne}"
            log.ajouter(SOURCE, "ambigu", "Numéro de devis non reconnu", ligne=ligne, champ="numero",
                        brute=r["numero"], retenue=numero, a_trancher=True)
        elif numero != texte_brut(r["numero"]):
            log.ajouter(SOURCE, "correction", "Numéro mis au format D2026-XXX", ligne=ligne, champ="numero",
                        brute=r["numero"], retenue=numero)

        if est_vide(r["client"]):
            log.ajouter(SOURCE, "valeur_manquante", "Client absent", ligne=ligne, champ="client", a_trancher=True)
        if est_vide(r["ville"]):
            log.ajouter(SOURCE, "valeur_manquante", "Ville absente", ligne=ligne, champ="ville", a_trancher=True)

        montant = parse_montant(r["montant"])
        if montant is None:
            if est_vide(r["montant"]):
                log.ajouter(SOURCE, "valeur_manquante", "Montant absent", ligne=ligne, champ="montant", a_trancher=True)
            else:
                log.ajouter(SOURCE, "ambigu", "Montant illisible", ligne=ligne, champ="montant",
                            brute=r["montant"], a_trancher=True)
        elif isinstance(r["montant"], str):
            log.ajouter(SOURCE, "correction", "Montant texte converti en nombre", ligne=ligne, champ="montant",
                        brute=r["montant"], retenue=montant)

        taux, rge = _normaliser_tva(r["tva"], ligne, log)
        statut, relances = _normaliser_statut_et_relances(r["statut"], r["relance"], ligne, log)

        objets = decouper_liste(r["objet"])
        if not objets:
            log.ajouter(SOURCE, "valeur_manquante", "Objet du devis vide", ligne=ligne, champ="objet", a_trancher=True)
        for position, ouvrage in enumerate(objets, start=1):
            ouvrages.append({"ligne_source": ligne, "position": position, "ouvrage_source": ouvrage})

        lignes.append({
            "ligne_source": ligne,
            "numero": numero,
            "numero_source": texte_brut(r["numero"]),
            "date_devis": _normaliser_date(r["date"], ligne, log),
            "date_source": texte_brut(r["date"]),
            "client_source": texte_brut(r["client"]),
            "client_cle": cle_texte(r["client"]),
            "ville": normaliser_espaces(r["ville"]),
            "ville_cle": cle_texte(r["ville"]),
            "ville_source": texte_brut(r["ville"]),
            "objet_source": texte_brut(r["objet"]),
            "objet_cle": cle_texte(", ".join(objets)) if objets else None,
            "montant_ht": montant,
            "montant_source": texte_brut(r["montant"]),
            "taux_tva": taux,
            "mention_rge": rge,
            "tva_source": texte_brut(r["tva"]),
            "statut": statut,
            "statut_source": texte_brut(r["statut"]),
            "nb_relances": relances,
            "relance_source": texte_brut(r["relance"]),
            "remarque": normaliser_espaces(r["remarque"]),
        })

    devis = pd.DataFrame(lignes)
    devis.insert(0, "devis_id", range(1, len(devis) + 1))
    devis = marquer_doublons(devis, log)
    signaler_doublons_possibles(devis, log)
    verifier_numerotation(devis, log)

    ouvrages = pd.DataFrame(ouvrages, columns=["ligne_source", "position", "ouvrage_source"])
    ouvrages = ouvrages.merge(devis[["ligne_source", "devis_id"]], on="ligne_source")
    return devis, ouvrages


def main() -> None:
    log = JournalAnomalies()
    devis, ouvrages = extraire(trouver_fichier("devis"), log)
    print(f"devis : {len(devis)} lignes, dont {devis['doublon_de'].notna().sum()} doublons exacts ; "
          f"{len(ouvrages)} ouvrages")
    print(log.dataframe().groupby(["type_anomalie", "a_trancher"]).size().to_string())


if __name__ == "__main__":
    main()
