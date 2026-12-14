"""Génère data/clean/rapport_qualite.md à partir de la base produite.

Le rapport est entièrement reconstruit à chaque exécution (aucune date, pour que
deux exécutions sur les mêmes fichiers donnent exactement le même rapport).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

TITRES_SOURCES = {
    "devis": "Suivi des devis",
    "poses": "Planning des poses",
    "compta": "Export comptable",
    "referentiel": "Référentiel",
    "tarifs_perso": "Onglet « tarifs perso »",
}

REGLES = """\
- **Numéros de devis** : `D2`, `D26`, `2026/7`, `D2026-7` deviennent `D2026-002`, `D2026-026`, `D2026-007`.
- **Dates** : ordre jour/mois (convention française). Sans année (`11/10`), l'année 2026 est ajoutée ;
  `17-10-26` est lu comme le 17/10/2026. Les dates saisies comme vraies dates Excel sont gardées
  telles quelles, mais signalées quand jour et mois ont pu être inversés (jour ≤ 12).
- **Montants** : `8 330€`, `8600 €`, `1 470,00 €` deviennent des nombres. Les montants des devis sont HT
  (ce sont des multiples exacts des prix de vente de l'onglet « tarifs perso »).
- **TVA** : stockée en fraction (`0.055`, `0.10`, `0.20`). `RGE` dans la cellule donne `mention_rge = 1`.
  `?` ou vide : taux **NULL**, rien n'est déduit.
- **Statuts** : liste fermée `envoye`, `en_attente`, `signe`, `perdu`, `a_refaire`, `inconnu`.
  `signé`, `SIGNE` et `ok` donnent `signe` (`ok` est toujours signalé) ; `relancé 2x` donne `envoye`
  avec `nb_relances = 2` ; vide donne `inconnu`.
- **Relances** : vide = 0, `x` ou `oui` = 1, un chiffre = ce chiffre. Si le statut indique un nombre
  de relances, il prime et l'écart éventuel est signalé.
- **Clients** : même nom à la casse ou aux accents près = même client (`MME PASQUIER` = `Mme Pasquier`).
  Un chantier = un client dans une ville (les sources n'ont pas d'adresse).
- **Poses** : date reconstruite à partir de 2026, de la semaine ISO (`S12`) et du jour (`mar`, `Mardi`…).
  `Kevin + Théo` donne deux poseurs. L'intérim est anonyme : il est exclu du contrôle des conflits.
- **Compta** : montants chargés tels quels, **aucun sens débit/crédit n'est inversé** ; les écritures
  suspectes sont signalées.
- **Fournisseurs** : aucun rattachement automatique entre les noms de la compta ou des tarifs perso et
  ceux du référentiel. Le rattachement se fait dans `data/manual/fournisseur_alias.csv`.
- **Doublons** : jamais supprimés. Un doublon exact a `doublon_de` renseigné ; la vue `v_devis` les exclut.
- **Valeurs brutes** : chaque valeur normalisée est accompagnée de sa valeur d'origine (colonnes `*_source`).
"""


def _cellule(valeur) -> str:
    if valeur is None or (not isinstance(valeur, str) and pd.isna(valeur)):
        return ""
    texte = str(valeur).replace("|", "\\|").replace("\n", " ")
    return f"`{texte}`" if texte.strip() != texte or texte == "" else texte


def _tableau(df: pd.DataFrame) -> str:
    if df.empty:
        return "_Aucun._\n"
    lignes = ["| " + " | ".join(df.columns) + " |", "|" + "|".join("---" for _ in df.columns) + "|"]
    for ligne in df.itertuples(index=False):
        lignes.append("| " + " | ".join(_cellule(v) for v in ligne) + " |")
    return "\n".join(lignes) + "\n"


def _contexte(con: sqlite3.Connection) -> dict[str, dict[int, str]]:
    """Pour chaque source, ligne_source -> courte description lisible de la ligne."""
    contexte = {}
    contexte["devis"] = {
        ligne: f"{numero} · {client or '?'}"
        for ligne, numero, client in con.execute(
            "SELECT d.ligne_source, d.numero, c.nom FROM devis d LEFT JOIN clients c USING (client_id)")
    }
    contexte["poses"] = {
        ligne: f"{date or '?'} · {client or '?'}"
        for ligne, date, client in con.execute(
            "SELECT p.ligne_source, p.date_pose, c.nom FROM poses p LEFT JOIN clients c USING (client_id)")
    }
    contexte["compta"] = {
        ligne: f"{piece} · {libelle}"
        for ligne, piece, libelle in con.execute("SELECT ligne_source, piece_ref, libelle FROM ecritures_compta")
    }
    return contexte


def _section_synthese(con, anomalies: pd.DataFrame) -> list[str]:
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    comptes = pd.DataFrame({
        "Table": tables,
        "Lignes": [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables],
    })
    doublons = con.execute("SELECT COUNT(*) FROM devis WHERE doublon_de IS NOT NULL").fetchone()[0]
    par_type = (anomalies.pivot_table(index="source", columns="type_anomalie", values="anomalie_id",
                                      aggfunc="count", fill_value=0)
                .reset_index().rename(columns={"source": "Source"}))
    a_trancher = anomalies.groupby("source")["a_trancher"].sum().astype(int)
    par_type["À trancher"] = par_type["Source"].map(a_trancher).fillna(0).astype(int)
    return [
        "## 1. Synthèse\n",
        f"- **{len(anomalies)}** anomalies enregistrées (table `anomalies`), "
        f"dont **{int(anomalies['a_trancher'].sum())}** à trancher à la main.",
        f"- **{doublons}** doublons exacts de devis conservés et marqués ; la vue `v_devis` les exclut.\n",
        _tableau(comptes),
        "Anomalies par source et par type :\n",
        _tableau(par_type),
    ]


def _section_corrections(anomalies: pd.DataFrame) -> list[str]:
    corrections = anomalies[anomalies["type_anomalie"] == "correction"]
    lignes = []
    for (source, champ, description), groupe in corrections.groupby(["source", "champ", "description"], sort=True):
        paires = groupe[["valeur_brute", "valeur_retenue"]].drop_duplicates().head(3)
        exemples = " ; ".join(f"`{b}` → `{r}`" for b, r in paires.itertuples(index=False))
        lignes.append({"Source": source, "Champ": champ, "Correction": description,
                       "Nb": len(groupe), "Exemples": exemples})
    return [
        "## 3. Corrections appliquées\n",
        "Détail ligne par ligne : table `anomalies` (type `correction`).\n",
        _tableau(pd.DataFrame(lignes, columns=["Source", "Champ", "Correction", "Nb", "Exemples"])),
    ]


def _section_doublons(con, anomalies: pd.DataFrame, contexte) -> list[str]:
    exacts = pd.read_sql_query(
        """SELECT d.ligne_source AS "Ligne", d.numero_source AS "N° brut", d.numero AS "N°",
                  r.ligne_source AS "Doublon de la ligne", c.nom AS "Client", d.montant_ht AS "Montant HT"
           FROM devis d JOIN devis r ON r.devis_id = d.doublon_de
           LEFT JOIN clients c ON c.client_id = d.client_id ORDER BY d.ligne_source""", con)
    doublons = anomalies[anomalies["type_anomalie"] == "doublon"]
    exacts["Différences"] = exacts["Ligne"].map(
        doublons.set_index("ligne_source")["description"].str.extract(r"\((.*)\)")[0].to_dict())
    possibles = doublons[doublons["description"].str.startswith("Doublon possible")]
    possibles = pd.DataFrame({
        "Ligne": possibles["ligne_source"],
        "Devis": possibles["ligne_source"].map(contexte["devis"]),
        "N° brut": possibles["valeur_brute"],
        "À comparer": possibles["valeur_retenue"],
    })
    remarques = anomalies[anomalies["description"].str.contains("doublon ?", regex=False)]
    remarques = pd.DataFrame({"Ligne": remarques["ligne_source"],
                              "Devis": remarques["ligne_source"].map(contexte["devis"])})
    return [
        "## 4. Doublons\n",
        "### Doublons exacts (conservés, `doublon_de` renseigné)\n",
        "Même numéro, date, client, ville, objet, montant, TVA et statut.\n",
        _tableau(exacts),
        "### Doublons possibles (à trancher)\n",
        "Même client, même objet et même montant, mais numéros (et villes ou dates) différents.\n",
        _tableau(possibles),
        "### Remarques « doublon ? » de Bruno sans ligne semblable (à trancher)\n",
        "Aucune autre ligne n'a le même client, le même objet et le même montant.\n",
        _tableau(remarques),
    ]


def _section_a_trancher(anomalies: pd.DataFrame, contexte) -> list[str]:
    a_trancher = anomalies[anomalies["a_trancher"].astype(bool)
                           & (anomalies["type_anomalie"] != "doublon")
                           & ~anomalies["description"].str.contains("doublon ?", regex=False)
                           & (anomalies["champ"] != "fournisseur_alias")]
    sortie = ["## 5. Cas à trancher à la main\n",
              "Regroupés par source et par type de problème. La colonne « Ligne » renvoie au fichier brut "
              "(numéro de ligne Excel, ou du CSV pour la compta).\n"]
    for source in TITRES_SOURCES:
        bloc = a_trancher[a_trancher["source"] == source]
        if bloc.empty:
            continue
        sortie.append(f"### {TITRES_SOURCES[source]}\n")
        for description, groupe in bloc.groupby("description", sort=True):
            sortie.append(f"#### {description} ({len(groupe)})\n")
            table = pd.DataFrame({
                "Ligne": groupe["ligne_source"].astype("Int64"),
                "Repère": groupe["ligne_source"].map(contexte.get(source, {})),
                "Champ": groupe["champ"],
                "Valeur brute": groupe["valeur_brute"],
                "Valeur retenue": groupe["valeur_retenue"],
            })
            table = table.loc[:, table.notna().any()]  # retire les colonnes entièrement vides
            sortie.append(_tableau(table))
    return sortie


def _section_alias(con) -> list[str]:
    alias = pd.read_sql_query(
        """SELECT a.alias AS "Alias", a.vu_dans AS "Vu dans", f.nom AS "Fournisseur rattaché"
           FROM fournisseur_alias a LEFT JOIN fournisseurs f USING (fournisseur_id) ORDER BY a.alias""", con)
    noms = ", ".join(f"`{n}`" for (n,) in con.execute("SELECT nom FROM fournisseurs ORDER BY nom"))
    restant = int(alias["Fournisseur rattaché"].isna().sum())
    return [
        "## 6. Alias fournisseurs à rattacher\n",
        f"{restant} alias sur {len(alias)} ne sont rattachés à aucun fournisseur du référentiel. "
        "Pour les rattacher, remplir la colonne `fournisseur` de `data/manual/fournisseur_alias.csv` "
        f"avec l'un de ces noms exacts : {noms}. Laisser vide si le fournisseur n'est pas au référentiel "
        "(Leroy, Point P…), puis relancer le pipeline.\n",
        _tableau(alias),
    ]


def _section_signaux(con) -> list[str]:
    def valeur(requete):
        return con.execute(requete).fetchone()[0]

    nb_ventes = valeur("SELECT COUNT(*) FROM ecritures_compta WHERE journal = 'VE'")
    total_ventes = valeur("SELECT ROUND(SUM(credit), 2) FROM ecritures_compta WHERE journal = 'VE'") or 0
    total_fr = f"{total_ventes:,.2f}".replace(",", " ").replace(".", ",")
    poses_sans_devis = valeur("SELECT COUNT(*) FROM poses p WHERE NOT EXISTS "
                              "(SELECT 1 FROM devis d WHERE d.chantier_id = p.chantier_id)")
    return [
        "## 7. Signaux métier (pour les axes alertes et tableau de bord)\n",
        "Ce ne sont pas des erreurs de saisie, mais des faits utiles aux autres axes du projet.\n",
        f"- Devis à 5,5 % sans mention RGE (hors doublons) : "
        f"**{valeur('SELECT COUNT(*) FROM v_devis WHERE taux_tva = 0.055 AND NOT mention_rge')}**.",
        f"- Devis sans taux de TVA (hors doublons) : **{valeur('SELECT COUNT(*) FROM v_devis WHERE taux_tva IS NULL')}**.",
        f"- Poses avec heures réelles > prévues : "
        f"**{valeur('SELECT COUNT(*) FROM poses WHERE heures_reelles > heures_prevues')}**, dont "
        f"**{valeur('SELECT COUNT(*) FROM poses WHERE heures_reelles >= 1.25 * heures_prevues')}** à +25 % ou plus.",
        f"- Poses sans devis pour le même client dans la même ville : **{poses_sans_devis}** sur "
        f"{valeur('SELECT COUNT(*) FROM poses')} (détail : table `anomalies`, source `poses`). Le lien "
        "pose → devis par client × ville n'est donc pas fiable.",
        f"- Écritures de vente (VE) : **{nb_ventes}**, total au crédit **{total_fr} €** "
        "(HT ou TTC : non précisé dans l'export). Aucune facture ne cite de n° de devis : le rapprochement "
        "ne peut se faire que par client et montant.",
        "",
    ]


def ecrire(chemin_db: Path, chemin_rapport: Path, fichiers_sources: dict[str, str]) -> None:
    con = sqlite3.connect(chemin_db)
    try:
        anomalies = pd.read_sql_query("SELECT * FROM anomalies ORDER BY anomalie_id", con,
                                      dtype_backend="numpy_nullable")
        contexte = _contexte(con)
        parties = [
            "# Rapport qualité des données : Ateliers Michel\n",
            "> Généré par `python -m src.ingest.run_all` : ne pas modifier à la main, il est réécrit à chaque "
            "exécution. Données fictives (exercice pédagogique HETIC).\n",
            *_section_synthese(con, anomalies),
            "## 2. Règles de normalisation appliquées\n",
            REGLES,
            *_section_corrections(anomalies),
            *_section_doublons(con, anomalies, contexte),
            *_section_a_trancher(anomalies, contexte),
            *_section_alias(con),
            *_section_signaux(con),
            "## 8. Fichiers sources\n",
            "Lus en lecture seule ; empreintes SHA-256 vérifiées identiques avant et après l'exécution.\n",
            _tableau(pd.DataFrame({"Fichier (sous data/raw)": list(fichiers_sources),
                                   "SHA-256": list(fichiers_sources.values())})),
        ]
    finally:
        con.close()
    chemin_rapport.write_text("\n".join(parties), encoding="utf-8", newline="\n")
