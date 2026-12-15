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

TABLE = "ecritures_compta"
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


def _controler_sens(journal_code, libelle, debit, credit, est_avoir, signaler) -> None:
    """Contrôle le sens débit / crédit ; ne corrige rien, signale seulement."""
    if debit is not None and credit is not None:
        meme = " (même montant)" if debit == credit else ""
        signaler("débit et crédit remplis sur la même écriture" + meme, "debit")
        return
    if debit is None and credit is None:
        signaler("écriture sans montant", "debit")
        return
    sens = "debit" if debit is not None else "credit"
    mots = {"debit": "débit", "credit": "crédit"}
    if journal_code == "AC":
        if est_avoir and sens == "debit":
            signaler("avoir fournisseur passé au débit comme un achat", "debit")
        elif not est_avoir and sens == "credit":
            signaler("facture d'achat au crédit", "credit")
    elif journal_code == "VE" and sens == "debit":
        signaler("facture de vente au débit", "debit")
    elif journal_code == "BQ":
        attendu = sens_banque_attendu(libelle)
        if attendu and attendu != sens:
            detail = f"{libelle.rstrip(' ?')} au {mots[sens]}, attendu au {mots[attendu]}"
            signaler(f"banque, sens inhabituel : {detail}", sens)


def extraire(path, journal: JournalAnomalies) -> pd.DataFrame:
    """Une ligne par écriture ; « id » = rang d'insertion (le SERIAL attribuera la même valeur)."""
    fichier = path.name
    brut = lire(path)
    lignes = []
    for _, r in brut.iterrows():
        ligne = int(r["ligne_source"])
        piece = (r["PieceRef"] or "").strip()

        def signaler(probleme, champ, brute=None, action="a_verifier"):
            journal.ajouter(fichier, probleme, action, ligne=ligne, table=TABLE, id_cible=piece, champ=champ,
                            brute=brute if brute is not None else f"Debit={r['Debit']} ; Credit={r['Credit']}")

        code = (r["JournalCode"] or "").strip().upper()
        if code not in JOURNAUX:
            signaler("journal inconnu", "journal", r["JournalCode"])

        jour = parse_date(r["EcritureDate"])
        if jour is None:
            signaler("date d'écriture illisible", "date_ecriture", r["EcritureDate"])
        else:
            journal.compter(fichier, "date_ecriture", "date AAAAMMJJ convertie en ISO", r["EcritureDate"],
                            jour.isoformat())

        debit, credit = parse_montant(r["Debit"]), parse_montant(r["Credit"])
        for champ, valeur, brute in (("debit", debit, r["Debit"]), ("credit", credit, r["Credit"])):
            if valeur is None and not est_vide(brute):
                signaler("montant illisible", champ, brute)
            elif valeur is not None:
                journal.compter(fichier, champ, "montant à virgule décimale converti", brute, valeur)

        libelle = normaliser_espaces(r["EcritureLib"])
        est_avoir, client = False, None
        if code == "AC":
            _, est_avoir = parse_libelle_achat(libelle)
        elif code == "VE":
            client = parse_libelle_vente(libelle)
            if client is None:
                signaler("client illisible dans le libellé de vente", "libelle", r["EcritureLib"])
        elif code == "BQ" and libelle and libelle.endswith("?"):
            signaler("virement sans client identifié (« ? »)", "libelle", r["EcritureLib"])

        _controler_sens(code, libelle or "", debit, credit, est_avoir, signaler)

        lignes.append({
            "id": len(lignes) + 1,
            "ligne_source": ligne,
            "journal": code,
            "date_ecriture": None if jour is None else jour.isoformat(),
            "date_ecriture_source": r["EcritureDate"] or None,
            "compte": (r["CompteNum"] or "").strip(),
            "compte_lib": normaliser_espaces(r["CompteLib"]),
            "piece_ref": piece,
            "libelle": r["EcritureLib"] or None,
            "debit": debit,
            "debit_source": r["Debit"] or None,
            "credit": credit,
            "credit_source": r["Credit"] or None,
            "devis_id": None,  # aucun rapprochement par déduction (contrat §2)
            "client_source": client,
            "client_cle": cle_texte(client),
        })

    ecritures = pd.DataFrame(lignes)
    for piece, groupe in ecritures.groupby("piece_ref"):
        if len(groupe) > 1:
            for ligne in groupe["ligne_source"]:
                journal.ajouter(fichier, "référence de pièce en double", "a_verifier", ligne=ligne,
                                table=TABLE, id_cible=piece, champ="piece_ref", brute=piece)
    return ecritures


def main() -> None:
    journal = JournalAnomalies()
    ecritures = extraire(trouver_fichier("compta"), journal)
    print(f"compta : {len(ecritures)} écritures ({ecritures['journal'].value_counts().to_dict()})")
    print(journal.dataframe().groupby("probleme").size().to_string())


if __name__ == "__main__":
    main()
