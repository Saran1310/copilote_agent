"""Ingestion de l'export comptable du cabinet (CSV latin-1, « ; », décimales à virgule).

Les montants sont chargés tels quels : aucun sens débit / crédit n'est inversé.
Les écritures suspectes (avoir au débit, débit et crédit remplis, montant absent,
sens inhabituel en banque) sont signalées dans le journal des anomalies.

Usage seul : python -m src.ingest.compta
"""

from __future__ import annotations

import io
import re

import pandas as pd

from .common import JournalAnomalies, trouver_fichier
from .normalize import cle_texte, est_vide, normaliser_espaces, parse_date, parse_montant

SOURCE = "compta"
ENCODAGE = "latin-1"
SEPARATEUR = ";"
COLONNES = ["JournalCode", "EcritureDate", "CompteNum", "CompteLib", "PieceRef", "EcritureLib", "Debit", "Credit"]
JOURNAUX = ("VE", "AC", "BQ")

# Sens attendu sur le compte banque 512 : un encaissement est au débit, une sortie au crédit.
SENS_ATTENDU_BANQUE = {
    "vir client": "debit",
    "urssaf": "credit",
    "loyer atelier": "credit",
    "cb carburant": "credit",
    "frais bancaires": "credit",
}


def parse_libelle_achat(libelle) -> tuple[str | None, bool]:
    """'KPRO avoir' -> ('KPRO', True) ; 'FENETRALU fact' -> ('FENETRALU', False) ; 'Leroy' -> ('Leroy', False)."""
    texte = normaliser_espaces(libelle)
    if texte is None:
        return None, False
    m = re.fullmatch(r"(?i)(.+?)\s+(avoir|fact|facture)", texte)
    if m:
        return m.group(1), m.group(2).lower() == "avoir"
    return texte, False


def parse_libelle_vente(libelle) -> str | None:
    """'Fact Mme Pasquier' -> 'Mme Pasquier'."""
    texte = normaliser_espaces(libelle)
    if texte is None:
        return None
    m = re.fullmatch(r"(?i)fact(?:ure)?\.?\s+(.+)", texte)
    return m.group(1) if m else None


def sens_banque_attendu(libelle) -> str | None:
    cle = (cle_texte(libelle) or "").rstrip(" ?")
    return SENS_ATTENDU_BANQUE.get(cle)


def lire(path) -> pd.DataFrame:
    """Lit le CSV en sautant les lignes de commentaire (« # ») ; garde tout en texte."""
    lignes = path.read_bytes().decode(ENCODAGE).splitlines()
    saut = 0
    while saut < len(lignes) and lignes[saut].lstrip().startswith("#"):
        saut += 1
    df = pd.read_csv(io.StringIO("\n".join(lignes[saut:])), sep=SEPARATEUR, dtype=str, keep_default_na=False)
    manquantes = set(COLONNES) - set(df.columns)
    if manquantes:
        raise ValueError(f"{path.name} : colonnes absentes {sorted(manquantes)}")
    # ligne 1 du fichier = première ligne ; l'en-tête est à la ligne saut + 1.
    df.insert(0, "ligne_source", df.index + saut + 2)
    return df


def _controler_sens(journal, libelle, debit, credit, est_avoir, ligne, log: JournalAnomalies) -> None:
    def signaler(type_anomalie, description, brute=None):
        log.ajouter(SOURCE, type_anomalie, description, ligne=ligne, champ="debit/credit",
                    brute=brute if brute is not None else f"debit={debit} ; credit={credit}", a_trancher=True)

    if debit is not None and credit is not None:
        signaler("incoherence", "Débit et crédit remplis sur la même écriture")
        return
    if debit is None and credit is None:
        signaler("valeur_manquante", "Écriture sans montant")
        return
    sens = "debit" if debit is not None else "credit"
    if journal == "AC":
        if est_avoir and sens == "debit":
            signaler("incoherence", "Avoir fournisseur au débit (attendu au crédit)")
        elif not est_avoir and sens == "credit":
            signaler("incoherence", "Facture d'achat au crédit (attendue au débit)")
    elif journal == "VE" and sens == "debit":
        signaler("incoherence", "Facture de vente au débit (attendue au crédit)")
    elif journal == "BQ":
        attendu = sens_banque_attendu(libelle)
        if attendu and attendu != sens:
            mots = {"debit": "débit", "credit": "crédit"}
            signaler("incoherence",
                     f"Banque : {libelle.rstrip(' ?')} au {mots[sens]} (attendu au {mots[attendu]})")


def extraire(path, log: JournalAnomalies) -> pd.DataFrame:
    brut = lire(path)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        journal = (r["JournalCode"] or "").strip().upper()
        if journal not in JOURNAUX:
            log.ajouter(SOURCE, "incoherence", "Journal inconnu", ligne=ligne, champ="JournalCode",
                        brute=r["JournalCode"], a_trancher=True)

        jour = parse_date(r["EcritureDate"])
        if jour is None:
            log.ajouter(SOURCE, "ambigu", "Date d'écriture illisible", ligne=ligne, champ="EcritureDate",
                        brute=r["EcritureDate"], a_trancher=True)

        debit, credit = parse_montant(r["Debit"]), parse_montant(r["Credit"])
        for champ, valeur, brute in (("Debit", debit, r["Debit"]), ("Credit", credit, r["Credit"])):
            if valeur is None and not est_vide(brute):
                log.ajouter(SOURCE, "ambigu", "Montant illisible", ligne=ligne, champ=champ, brute=brute, a_trancher=True)

        libelle = normaliser_espaces(r["EcritureLib"])
        alias, est_avoir, client = None, False, None
        if journal == "AC":
            alias, est_avoir = parse_libelle_achat(libelle)
        elif journal == "VE":
            client = parse_libelle_vente(libelle)
            if client is None:
                log.ajouter(SOURCE, "ambigu", "Client non lisible dans le libellé de vente", ligne=ligne,
                            champ="EcritureLib", brute=r["EcritureLib"], a_trancher=True)
        elif journal == "BQ" and libelle and libelle.endswith("?"):
            log.ajouter(SOURCE, "ambigu", "Libellé bancaire incertain (« ? »)", ligne=ligne, champ="EcritureLib",
                        brute=r["EcritureLib"], a_trancher=True)

        _controler_sens(journal, libelle or "", debit, credit, est_avoir, ligne, log)

        lignes.append({
            "ligne_source": ligne,
            "journal": journal,
            "date_ecriture": None if jour is None else jour.isoformat(),
            "date_source": r["EcritureDate"],
            "compte_num": (r["CompteNum"] or "").strip(),
            "compte_lib": normaliser_espaces(r["CompteLib"]),
            "piece_ref": (r["PieceRef"] or "").strip(),
            "libelle": r["EcritureLib"] or None,
            "debit": debit,
            "debit_source": r["Debit"] or None,
            "credit": credit,
            "credit_source": r["Credit"] or None,
            "est_avoir": est_avoir,
            "client_source": client,
            "client_cle": cle_texte(client),
            "fournisseur_alias": alias,
        })

    ecritures = pd.DataFrame(lignes)
    ecritures.insert(0, "ecriture_id", range(1, len(ecritures) + 1))
    for piece, groupe in ecritures.groupby("piece_ref"):
        if len(groupe) > 1:
            for ligne in groupe["ligne_source"]:
                log.ajouter(SOURCE, "incoherence", "Référence de pièce en double", ligne=ligne, champ="PieceRef",
                            brute=piece, a_trancher=True)
    return ecritures


def main() -> None:
    log = JournalAnomalies()
    ecritures = extraire(trouver_fichier("compta"), log)
    print(f"compta : {len(ecritures)} écritures ({ecritures['journal'].value_counts().to_dict()})")
    print(log.dataframe().groupby("description").size().to_string())


if __name__ == "__main__":
    main()
