"""Génère data/clean/rapport_qualite.md à partir de la base produite.

Le rapport est entièrement reconstruit à chaque exécution (aucune date : deux
exécutions sur les mêmes fichiers donnent exactement le même rapport).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ACTIONS = {
    "a_verifier": "À vérifier à la main",
    "corrigee": "Corrigées par hypothèse",
    "ignoree": "Lignes écartées",
}

REGLES = """\
Règles du contrat (section 2), appliquées sans exception :

- **Numéros** : `D2`, `D26`, `2026/7` deviennent `D2026-002`, `D2026-026`, `D2026-007` (colonne `id`) ;
  le numéro d'origine reste dans `numero_origine`.
- **Statuts** : `signé`, `SIGNE`, `ok` → `signe` (`ok` est tracé, à confirmer) ; `envoyé`, `relancé 2x`,
  `en attente` → `envoye` ; `perdu` → `refuse` ; `à refaire` → `brouillon` ; vide → `inconnu`.
- **TVA** (en %) : `5,5 RGE`, `5,5`, `5.5%` → 5.5 ; `10`, `10%` → 10 ; `20` → 20 ; `?` et vide → NULL.
- **Relances** : `2` → 2 ; `oui`, `x` → 1 ; vide → NULL. Si la colonne est vide et que le statut dit
  « relancé Nx », on prend N (tracé) ; si les deux se contredisent, la colonne fait foi (tracé).
- **Dates** : ordre jour/mois ; sans année, 2026 (tracé). `date_envoi` = date du devis pour les statuts
  `envoye`, `signe` et `refuse` (le suivi n'a pas de date d'envoi).
- **Montants** : pris comme HT hors pose (hypothèse du contrat). `total_tva` et `total_ttc` sont calculés
  quand le taux est connu, NULL sinon.
- **Doublons** : les 3 lignes marquées `DOUBLON` sont supprimées (tracées, action `ignoree`) ; les lignes
  marquées `doublon ?` sont gardées et signalées.
- **Lignes de devis** : aucune pour le suivi, qui ne donne pas les quantités. Les vieux devis PDF donnent des
  lignes (`3 x Porte-fenêtre PVC` → produit, quantité 3, prix unitaire = montant / quantité ; `Pose et dépose`,
  `Pose incluse ?` → pose). Elles ne sont rattachées à un devis que si le numéro du PDF, normalisé comme dans
  le suivi, y existe pour le même client ; sinon rien n'est rattaché (anomalie à vérifier). Toutes les lignes
  lues sont dans `data/clean/devis_pdf/lignes_extraites.csv`. Totaux, TVA et attestation sont contrôlés,
  jamais corrigés.
- **Factures fournisseurs** : pas d'OCR ; les 6 factures sont saisies à la main dans `data/manual/`
  (`confiance_ocr` = 1.0, saisie vérifiée). `fichier_source` est le nom exact du scan dans `data/raw`, retrouvé
  par son numéro ; les noms dont l'accent a été abîmé au dézippage ne sont pas renommés mais signalés.
  Contrôlés sans correction : somme des lignes = HT, HT × 20 % = TVA, HT + TVA = TTC, présence dans l'export
  compta (`piece_ref`), mentions manuscrites (« voir avoir », paiement daté d'avant la facture).
  Les réfs lues (`FENPVC2V`, `PF PVC`…) vont dans `produits_alias` (source `facture`).
- **Réfs produits** : une écriture est rattachée à une réf de Bruno si elle égale sa réf ou sa désignation à la
  casse, aux accents, aux espaces et à la ponctuation près ; sinon elle est signalée.
- **Clients** : même nom à la casse, aux accents et aux espaces près = même client ; `nom_source` garde les
  variantes. `ville` reste NULL : le suivi donne la ville du chantier, pas celle du client.
- **Chantiers** : un client dans une ville. `etage_sans_ascenseur` est vrai quand un devis du chantier porte
  la remarque « 3e étage sans asc. » (tracé), NULL sinon.
- **Poses** : `jour` en toutes lettres (`lun` → `lundi`) ; semaine `S12` → 12.
- **Compta** : montants chargés tels quels, aucun sens débit / crédit n'est inversé ; `devis_id` reste NULL
  (pas de rapprochement par déduction).
- **Valeurs brutes** : chaque colonne nettoyée a sa colonne `<colonne>_source`.
"""


def _cellule(valeur) -> str:
    if valeur is None or (not isinstance(valeur, str) and pd.isna(valeur)):
        return ""
    texte = str(valeur).replace("|", "\\|").replace("\n", " ")
    return f"`{texte}`" if texte.strip() != texte else texte


def _tableau(df: pd.DataFrame) -> str:
    if df.empty:
        return "_Aucune._\n"
    lignes = ["| " + " | ".join(df.columns) + " |", "|" + "|".join("---" for _ in df.columns) + "|"]
    for ligne in df.itertuples(index=False):
        lignes.append("| " + " | ".join(_cellule(v) for v in ligne) + " |")
    return "\n".join(lignes) + "\n"


def categorie(probleme: str) -> str:
    """'doublon possible : même client… que D2026-089' -> 'doublon possible'."""
    return probleme.split(" : ")[0]


def _synthese(con, anomalies: pd.DataFrame) -> list[str]:
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    comptes = pd.DataFrame({"Table": tables,
                            "Lignes": [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables]})
    croise = pd.crosstab(anomalies["fichier_source"], anomalies["action"]).reindex(columns=list(ACTIONS),
                                                                                  fill_value=0)
    croise = croise.rename(columns=ACTIONS).reset_index().rename(columns={"fichier_source": "Fichier"})
    par_action = anomalies["action"].value_counts()
    return [
        "## 1. Synthèse\n",
        f"- **{len(anomalies)}** anomalies dans la table `anomalies` : "
        f"**{par_action.get('a_verifier', 0)}** à vérifier, **{par_action.get('corrigee', 0)}** corrigées par "
        f"hypothèse, **{par_action.get('ignoree', 0)}** lignes écartées.",
        "- Les simples conversions de format ne sont pas des anomalies : elles sont comptées en section 3.\n",
        _tableau(comptes),
        "Anomalies par fichier et par action :\n",
        _tableau(croise),
    ]


def _conversions(conversions: pd.DataFrame) -> list[str]:
    table = conversions.rename(columns={"fichier_source": "Fichier", "champ": "Champ", "conversion": "Conversion",
                                        "nb": "Nb", "exemples": "Exemples"})
    return ["## 3. Conversions de format\n",
            "Valeurs nettoyées sans hypothèse ; la valeur brute reste dans la colonne `<colonne>_source`.\n",
            _tableau(table)]


def _doublons(anomalies: pd.DataFrame) -> list[str]:
    def extrait(masque):
        bloc = anomalies[masque]
        return pd.DataFrame({"Ligne": bloc["ligne_source"], "Devis": bloc["id_cible"],
                             "Constat": bloc["probleme"].str.split(" : ", n=1).str[-1]})

    probleme = anomalies["probleme"]
    return [
        "## 4. Doublons\n",
        "### Lignes `DOUBLON` supprimées\n",
        _tableau(extrait(probleme.str.startswith("doublon : "))),
        "### Doublons possibles et remarques « doublon ? » (gardés, à vérifier)\n",
        _tableau(extrait(probleme.str.startswith(("doublon possible", "doublon ?")))),
    ]


def _par_action(anomalies: pd.DataFrame, action: str, numero: int, detail: bool) -> list[str]:
    bloc = anomalies[(anomalies["action"] == action) & ~anomalies["probleme"].str.startswith("doublon")]
    sortie = [f"## {numero}. {ACTIONS[action]}\n"]
    if bloc.empty:
        return sortie + ["_Aucune._\n"]
    for fichier, par_fichier in bloc.groupby("fichier_source", sort=True):
        sortie.append(f"### {fichier}\n")
        for cat, groupe in par_fichier.groupby(par_fichier["probleme"].map(categorie), sort=True):
            sortie.append(f"#### {cat} ({len(groupe)})\n")
            if detail:
                table = pd.DataFrame({
                    "Ligne": groupe["ligne_source"], "Table": groupe["table_cible"], "Id": groupe["id_cible"],
                    "Champ": groupe["champ"], "Valeur brute": groupe["valeur_brute"],
                    "Détail": groupe["probleme"].str.split(" : ", n=1).str[1],
                })
                sortie.append(_tableau(table.loc[:, table.notna().any()]))
            else:
                ids = ", ".join(str(i) for i in groupe["id_cible"].dropna().unique())
                sortie.append(f"{ids or '—'}\n")
    return sortie


def _euros(montant) -> str:
    """Montant au format français : 210 450,00 (espace fine insécable)."""
    return f"{(montant or 0):,.2f}".replace(",", "\u202f").replace(".", ",")


def _signaux(con) -> list[str]:
    def valeur(requete):
        return con.execute(requete).fetchone()[0]

    sans_rge = valeur("SELECT COUNT(*) FROM devis WHERE taux_tva = 5.5 "
                      "AND UPPER(taux_tva_source) NOT LIKE '%RGE%'")
    depasse = valeur("SELECT COUNT(*) FROM poses WHERE heures_reelles > heures_prevues")
    depasse_25 = valeur("SELECT COUNT(*) FROM poses WHERE heures_reelles >= 1.25 * heures_prevues")
    nb_ventes = valeur("SELECT COUNT(*) FROM ecritures_compta WHERE journal = 'VE'")
    total_ventes = valeur("SELECT ROUND(SUM(credit), 2) FROM ecritures_compta WHERE journal = 'VE'") or 0
    tdb = con.execute("SELECT taux_signature, ca_signe_ht, ca_prevu_ht FROM v_tableau_de_bord").fetchone()
    taux = "non calculable" if tdb[0] is None else f"{tdb[0]:.2f}".replace(".", ",")
    return [
        "## 8. Signaux métier (pour les autres axes)\n",
        "Ce ne sont pas des erreurs de saisie, mais des faits utiles aux alertes et au tableau de bord.\n",
        f"- Vue `v_tableau_de_bord` : taux de signature **{taux}** (signés / (signés + refusés)), "
        f"CA signé **{_euros(tdb[1])} € HT**, "
        f"CA prévu **{_euros(tdb[2])} € HT** (devis envoyés, non pondéré).",
        "- Vue `v_devis_sans_reponse` : devis envoyés sans réponse depuis 15 jours ou plus, "
        "calculée au jour de la requête (non reprise ici pour garder le rapport reproductible).",
        f"- Devis à 5,5 % sans mention RGE : **{sans_rge}**.",
        f"- Poses avec heures réelles > prévues : **{depasse}**, dont **{depasse_25}** à +25 % ou plus.",
        f"- Écritures de vente (VE) : **{nb_ventes}**, total au crédit **{_euros(total_ventes)} €** "
        "(HT ou TTC : non précisé). Aucune facture ne cite de n° de devis.",
        "",
    ]


def _graphe(lignes_graphe: dict[str, int]) -> list[str]:
    table = pd.DataFrame({"Fichier": [f"data/clean/graphe/{n}.csv" for n in lignes_graphe],
                          "Lignes": list(lignes_graphe.values())})
    return ["## 9. Exports pour le graphe (P2)\n",
            "Produits, fournisseurs, règles et accords ne sont pas dans la base SQL (contrat §1) : "
            "ils sont fournis en CSV, colonnes nommées comme au §3. Taux et remises en %.\n",
            _tableau(table)]


def ecrire(chemin_db: Path, chemin_rapport: Path, fichiers_sources: dict[str, str],
           conversions: pd.DataFrame, lignes_graphe: dict[str, int]) -> None:
    con = sqlite3.connect(chemin_db)
    try:
        anomalies = pd.read_sql_query("SELECT * FROM anomalies ORDER BY id", con, dtype_backend="numpy_nullable")
        parties = [
            "# Rapport qualité des données : Ateliers Michel\n",
            "> Généré par `python -m src.ingest.run_all` : ne pas modifier à la main, il est réécrit à chaque "
            "exécution. Données fictives (exercice pédagogique HETIC). Modèle : contrat du groupe, section 2.\n",
            *_synthese(con, anomalies),
            "## 2. Règles de nettoyage\n",
            REGLES,
            *_conversions(conversions),
            *_doublons(anomalies),
            *_par_action(anomalies, "a_verifier", 5, detail=True),
            *_par_action(anomalies, "corrigee", 6, detail=False),
            *_par_action(anomalies, "ignoree", 7, detail=True),
            *_signaux(con),
            *_graphe(lignes_graphe),
            "## 10. Fichiers sources\n",
            "Lus en lecture seule ; empreintes SHA-256 vérifiées identiques avant et après l'exécution.\n",
            _tableau(pd.DataFrame({"Fichier (sous data/)": list(fichiers_sources),
                                   "SHA-256": list(fichiers_sources.values())})),
        ]
    finally:
        con.close()
    chemin_rapport.write_text("\n".join(parties), encoding="utf-8", newline="\n")
