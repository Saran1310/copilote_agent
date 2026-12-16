"""Factures fournisseurs -> tables factures et lignes_facture (contrat §2).

Usage seul (depuis la racine du dépôt) : python -m src.ingest.factures

Pas d'OCR : les 6 factures scannées ont été transcrites à la main dans
data/manual/factures_saisies.csv et data/manual/lignes_facture_saisies.csv
(UTF-8, séparateur « ; », point décimal, dates ISO). Saisie vérifiée : confiance_ocr = 1.0.

fichier_source est le nom exact du scan dans data/raw/…/03-Factures-fournisseurs-scannees,
retrouvé par son numéro (« scan_Numérisation_20260392.jpg » -> « …_20260392.jpg ») : deux noms
ont un accent abîmé au dézippage (« Nume╠ürisation »). Les fichiers bruts ne sont pas renommés ;
le nom abîmé est signalé (a_verifier). Un scan introuvable arrête le pipeline.

Contrôles (anomalies a_verifier, rien n'est corrigé) :
- somme des lignes (quantité × prix unitaire) = montant_ht ; montant_ht × 20 % = montant_tva ;
  montant_ht + montant_tva = montant_ttc ;
- facture absente de l'export compta (factures.id = ecritures_compta.piece_ref) ;
- mention manuscrite « voir avoir » (un avoir est à rapprocher) ;
- mention de paiement datée d'avant la facture (« payé chq 12/03 » sur une facture du 01/09).
Les autres mentions (« PAYÉ ») ne posent pas de problème : le schéma n'a pas de colonne pour elles.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

import pandas as pd

from .common import JournalAnomalies
from .normalize import cle_texte, est_vide, normaliser_espaces

TABLE = "factures"
TAUX_TVA_FACTURES = 20.0      # contrat §2 : 20 % sur toutes les factures vues
CONFIANCE_SAISIE = 1.0        # transcription manuelle vérifiée
ECART_CENTIMES = 0.005

COLONNES_FACTURES = [
    "id", "fournisseur", "date_facture", "date_facture_source", "montant_ht", "montant_ht_source",
    "montant_tva", "montant_tva_source", "montant_ttc", "montant_ttc_source", "taux_tva", "taux_tva_source",
    "fichier_source", "confiance_ocr", "mention_manuscrite", "ligne_source",
]
COLONNES_LIGNES = [
    "facture_id", "ref_fournisseur", "designation", "quantite", "quantite_source", "prix_unitaire_ht",
    "prix_unitaire_ht_source", "ligne_source",
]


def lire_csv(chemin: Path) -> pd.DataFrame:
    """Valeurs gardées en texte ; ligne_source = numéro de ligne du fichier (en-tête = 1)."""
    df = pd.read_csv(chemin, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
    df = df.map(lambda v: None if est_vide(v) else v.strip())
    df["ligne_source"] = range(2, len(df) + 2)
    return df


def nombre(valeur) -> float | None:
    """Nombre à point décimal (« 9371.72 ») ; None si vide ou illisible."""
    if est_vide(valeur):
        return None
    try:
        return float(str(valeur).replace(" ", ""))
    except ValueError:
        return None


def date_iso(valeur) -> str | None:
    if est_vide(valeur):
        return None
    try:
        return date.fromisoformat(str(valeur)).isoformat()
    except ValueError:
        return None


def date_mention(mention: str | None, annee: int) -> date | None:
    """« payé chq 12/03 » -> 12 mars de l'année de la facture ; None sans date jj/mm."""
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", mention or "")
    if not m:
        return None
    try:
        return date(annee, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def construire(brut_factures: pd.DataFrame, brut_lignes: pd.DataFrame, fichier_factures: str,
               fichier_lignes: str, journal: JournalAnomalies) -> tuple[pd.DataFrame, pd.DataFrame]:
    factures = []
    for _, r in brut_factures.iterrows():
        def illisible(champ, valeur):
            journal.ajouter(fichier_factures, f"{champ} illisible dans la saisie", "a_verifier",
                            ligne=r["ligne_source"], table=TABLE, id_cible=r["id"], champ=champ, brute=valeur)

        valeurs = {}
        for champ in ("montant_ht", "montant_tva", "montant_ttc", "taux_tva"):
            valeurs[champ] = nombre(r[champ])
            if valeurs[champ] is None and not est_vide(r[champ]):
                illisible(champ, r[champ])
        date_facture = date_iso(r["date_facture"])
        if date_facture is None and not est_vide(r["date_facture"]):
            illisible("date_facture", r["date_facture"])
        factures.append({
            "id": r["id"], "fournisseur": normaliser_espaces(r["fournisseur"]),
            "date_facture": date_facture, "date_facture_source": r["date_facture"],
            **{c: valeurs[c] for c in ("montant_ht", "montant_tva", "montant_ttc", "taux_tva")},
            **{f"{c}_source": r[c] for c in ("montant_ht", "montant_tva", "montant_ttc", "taux_tva")},
            "fichier_source": r["fichier_source"], "confiance_ocr": CONFIANCE_SAISIE,
            "mention_manuscrite": r.get("mention_manuscrite"), "ligne_source": r["ligne_source"],
        })
    table_factures = pd.DataFrame(factures, columns=COLONNES_FACTURES)

    ids = set(table_factures["id"])
    lignes = []
    for _, r in brut_lignes.iterrows():
        if r["facture_id"] not in ids:  # la clé étrangère ne le permettrait pas
            journal.ajouter(fichier_lignes, "ligne rattachée à une facture inconnue", "ignoree",
                            ligne=r["ligne_source"], table="lignes_facture", id_cible=r["facture_id"],
                            champ="facture_id", brute=r["facture_id"])
            continue
        lignes.append({
            "facture_id": r["facture_id"], "ref_fournisseur": r["ref_fournisseur"], "designation": r["designation"],
            "quantite": nombre(r["quantite"]), "quantite_source": r["quantite"],
            "prix_unitaire_ht": nombre(r["prix_unitaire_ht"]), "prix_unitaire_ht_source": r["prix_unitaire_ht"],
            "ligne_source": r["ligne_source"],
        })
    return table_factures, pd.DataFrame(lignes, columns=COLONNES_LIGNES)


def controler(factures: pd.DataFrame, lignes: pd.DataFrame, pieces_compta: set[str], fichier: str,
              journal: JournalAnomalies) -> None:
    """Totaux, présence en compta et mentions manuscrites : signalés, jamais corrigés."""
    for _, f in factures.iterrows():
        def signaler(probleme, champ, valeur):
            journal.ajouter(fichier, probleme, "a_verifier", ligne=f["ligne_source"], table=TABLE,
                            id_cible=f["id"], champ=champ, brute=valeur)

        ht, tva, ttc = f["montant_ht"], f["montant_tva"], f["montant_ttc"]
        siennes = lignes[lignes["facture_id"] == f["id"]]
        if siennes.empty:
            signaler("facture sans ligne", "montant_ht", f["montant_ht_source"])
        elif ht is not None:
            somme = round(float((siennes["quantite"] * siennes["prix_unitaire_ht"]).sum()), 2)
            if abs(somme - ht) > ECART_CENTIMES:
                signaler(f"somme des lignes différente du montant HT : {somme:.2f} €", "montant_ht",
                         f["montant_ht_source"])
        if f["taux_tva"] is not None and abs(f["taux_tva"] - TAUX_TVA_FACTURES) > ECART_CENTIMES:
            signaler("taux de TVA différent de 20 %", "taux_tva", f["taux_tva_source"])
        if ht is not None and tva is not None and abs(round(ht * TAUX_TVA_FACTURES / 100, 2) - tva) > ECART_CENTIMES:
            signaler(f"TVA différente de HT × 20 % : {round(ht * TAUX_TVA_FACTURES / 100, 2):.2f} € attendus",
                     "montant_tva", f["montant_tva_source"])
        if ht is not None and tva is not None and ttc is not None and abs(round(ht + tva, 2) - ttc) > ECART_CENTIMES:
            signaler(f"TTC différent de HT + TVA : {round(ht + tva, 2):.2f} € attendus", "montant_ttc",
                     f["montant_ttc_source"])

        if f["id"] not in pieces_compta:
            signaler("facture absente de l'export compta", "id", f["id"])

        mention = f["mention_manuscrite"]
        if est_vide(mention):
            continue
        if "avoir" in cle_texte(mention).split():
            signaler("mention manuscrite « voir avoir » : avoir à rapprocher", "mention_manuscrite", mention)
        if f["date_facture"] and re.search(r"\bpaye", cle_texte(mention)):
            jour_facture = date.fromisoformat(f["date_facture"])
            paiement = date_mention(mention, jour_facture.year)
            if paiement is not None and paiement < jour_facture:
                signaler(f"paiement noté avant la date de la facture : facture du {jour_facture:%d/%m}",
                         "mention_manuscrite", mention)


def nom_repare_zip(nom: str) -> str | None:
    """Nom UTF-8 relu en CP437 au dézippage (« Nume╠ürisation ») -> nom d'origine (NFC), sinon None."""
    try:
        repare = nom.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return None
    repare = unicodedata.normalize("NFC", repare)
    return repare if repare != nom else None


def trouver_scan(nom_saisi: str, dossier: Path) -> str:
    """Nom exact du scan dont le nom finit par le même numéro que la saisie ; erreur sinon."""
    m = re.search(r"_(\d+)\.[A-Za-z]+$", nom_saisi or "")
    if not m:
        raise ValueError(f"fichier_source « {nom_saisi} » : pas de numéro de scan (…_20260392.jpg) dans la saisie")
    numero = m.group(1)
    trouves = sorted(p.name for p in dossier.iterdir() if p.is_file() and re.search(rf"_{numero}\.[A-Za-z]+$", p.name))
    if len(trouves) != 1:
        raise FileNotFoundError(f"scan n° {numero} (saisi « {nom_saisi} ») : {len(trouves)} fichier(s) trouvé(s) "
                                f"dans {dossier} au lieu d'un seul {trouves}")
    return trouves[0]


def rattacher_scans(factures: pd.DataFrame, dossier: Path, journal: JournalAnomalies) -> pd.DataFrame:
    """fichier_source = nom exact du scan sur le disque ; nom abîmé ou différent signalé."""
    factures = factures.copy()
    for i, f in factures.iterrows():
        saisi, reel = f["fichier_source"], trouver_scan(f["fichier_source"], dossier)
        factures.at[i, "fichier_source"] = reel
        if reel == saisi:
            continue
        repare = nom_repare_zip(reel)
        if repare is not None and repare == unicodedata.normalize("NFC", saisi):
            probleme = f"nom du scan abîmé au dézippage (accent), fichier non renommé : nom d'origine {saisi}"
        else:
            probleme = f"nom du scan différent de la saisie, nom réel retenu : saisi {saisi}"
        journal.ajouter(reel, probleme, "a_verifier", ligne=f["ligne_source"], table=TABLE, id_cible=f["id"],
                        champ="fichier_source", brute=reel)
    return factures


def extraire(chemin_factures: Path, chemin_lignes: Path, dossier_scans: Path, pieces_compta: set[str],
             journal: JournalAnomalies) -> tuple[pd.DataFrame, pd.DataFrame]:
    factures, lignes = construire(lire_csv(chemin_factures), lire_csv(chemin_lignes), chemin_factures.name,
                                  chemin_lignes.name, journal)
    factures = rattacher_scans(factures, dossier_scans, journal)
    controler(factures, lignes, pieces_compta, chemin_factures.name, journal)
    return factures, lignes


def ecritures_produits(lignes: pd.DataFrame, fichier: str) -> list[tuple[str, str, int, str]]:
    """Réfs et désignations lues sur les factures, pour produits_alias (source facture)."""
    sortie = []
    for _, l in lignes.iterrows():
        for alias in (l["ref_fournisseur"], l["designation"]):
            if not est_vide(alias):
                sortie.append((alias, "facture", l["ligne_source"], fichier))
    return sortie


if __name__ == "__main__":
    from .common import FICHIERS_MANUELS, MANUAL_DIR, RAW_DIR, trouver_dossier

    journal = JournalAnomalies()
    f, l = extraire(MANUAL_DIR / FICHIERS_MANUELS["factures"], MANUAL_DIR / FICHIERS_MANUELS["lignes_facture"],
                    trouver_dossier("factures_scans", RAW_DIR), set(), journal)
    print(f[["id", "fournisseur", "date_facture", "montant_ht", "fichier_source"]].to_string(index=False))
    print(f"\n{len(l)} lignes ; anomalies (sans l'export compta) :")
    print(journal.dataframe()[["id_cible", "probleme"]].to_string(index=False))
