"""Fonctions pures de normalisation, partagées par toutes les sources.

Aucune de ces fonctions ne lit ni n'écrit de fichier : elles prennent une valeur
brute (telle que lue dans Excel ou le CSV) et renvoient une valeur normalisée,
ou None quand la valeur est vide ou illisible. C'est l'appelant qui décide s'il
faut signaler une anomalie.
"""

from __future__ import annotations

import numbers
import re
import unicodedata
from collections import Counter
from datetime import date, datetime

import pandas as pd

ANNEE = 2026

TAUX_TVA_VALIDES = (5.5, 10.0, 20.0)  # en pourcentage (contrat, section 2)

STATUTS = ("brouillon", "a_valider", "envoye", "signe", "refuse", "inconnu")

# Correspondance du contrat (section 2, reprise du suivi des devis).
_STATUTS_BRUTS = {
    "signe": "signe",
    "ok": "signe",  # « à confirmer, ambigu » : toujours tracé dans anomalies
    "envoye": "envoye",
    "en attente": "envoye",
    "perdu": "refuse",
    "a refaire": "brouillon",
}

_JOURS = {"lun": 1, "mar": 2, "mer": 3, "jeu": 4, "ven": 5, "sam": 6, "dim": 7}
NOMS_JOURS = {1: "lundi", 2: "mardi", 3: "mercredi", 4: "jeudi", 5: "vendredi", 6: "samedi", 7: "dimanche"}


# ---------------------------------------------------------------------------
# Texte
# ---------------------------------------------------------------------------

def est_vide(valeur) -> bool:
    """Vrai pour None, NaN, NaT et les chaînes vides ou blanches."""
    if valeur is None:
        return True
    if isinstance(valeur, str):
        return valeur.strip() == ""
    try:
        return bool(pd.isna(valeur))
    except (TypeError, ValueError):
        return False


def texte_brut(valeur) -> str | None:
    """Représentation texte fidèle de la valeur brute (colonnes *_source)."""
    if est_vide(valeur):
        return None
    if isinstance(valeur, datetime):
        return valeur.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(valeur, numbers.Integral) and not isinstance(valeur, bool):
        return str(int(valeur))
    if isinstance(valeur, numbers.Real) and not isinstance(valeur, bool):
        nombre = float(valeur)
        return str(int(nombre)) if nombre.is_integer() else repr(nombre)
    return str(valeur)


def sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c))


def normaliser_espaces(texte) -> str | None:
    """Supprime les espaces en trop (y compris insécables)."""
    if est_vide(texte):
        return None
    return re.sub(r"\s+", " ", str(texte).replace(" ", " ").replace(" ", " ")).strip()


def cle_texte(texte) -> str | None:
    """Clé de comparaison : sans accents, sans casse, espaces normalisés."""
    propre = normaliser_espaces(texte)
    if propre is None:
        return None
    return sans_accents(propre).casefold()


def cle_reference(texte) -> str | None:
    """Clé d'une réf ou désignation : cle_texte sans espaces ni ponctuation.

    'FENPVC2V', 'FEN PVC 2V', 'FEN-PVC-2V' -> 'fenpvc2v'.
    """
    cle = cle_texte(texte)
    return None if cle is None else re.sub(r"[^0-9a-z]", "", cle)


def est_majuscules(texte: str) -> bool:
    lettres = [c for c in texte if c.isalpha()]
    return bool(lettres) and all(c.isupper() for c in lettres)


_MOTS_PARTICULIERS = {"mme": "Mme", "m.": "M.", "mlle": "Mlle", "et": "et", "sci": "SCI", "de": "de", "du": "du"}


def titre_fr(texte: str) -> str:
    """Remet en casse « titre » un nom saisi en majuscules : 'MME BERTRAND-LEMOINE'."""
    mots = []
    for mot in normaliser_espaces(texte).split(" "):
        special = _MOTS_PARTICULIERS.get(mot.lower())
        if special:
            mots.append(special)
        else:
            mots.append("-".join(p[:1].upper() + p[1:].lower() for p in mot.split("-")))
    return " ".join(mots)


def choisir_forme_canonique(variantes: list[str]) -> str:
    """Choisit l'orthographe d'affichage parmi les variantes d'un même nom.

    On préfère les formes qui ne sont pas tout en majuscules, puis la plus
    fréquente, puis l'ordre alphabétique (pour un résultat reproductible).
    """
    propres = [normaliser_espaces(v) for v in variantes if not est_vide(v)]
    if not propres:
        raise ValueError("aucune variante non vide")
    candidates = [v for v in propres if not est_majuscules(v)]
    if not candidates:
        plus_frequente = sorted(Counter(propres).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        return titre_fr(plus_frequente)
    return sorted(Counter(candidates).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def type_client(nom: str) -> str | None:
    cle = cle_texte(nom) or ""
    if cle.startswith("copro"):
        return "copropriete"
    if cle.startswith(("mairie", "commune")):
        return "collectivite"
    if cle.startswith("sci "):
        return "sci"
    if re.match(r"(m\.|mme|mlle|mr)(\s|$)", cle):
        return "particulier"
    return None


def decouper_liste(texte, separateur: str = ",") -> list[str]:
    if est_vide(texte):
        return []
    return [p for p in (normaliser_espaces(x) for x in str(texte).split(separateur)) if p]


def decouper_equipe(texte) -> list[str]:
    """'Kevin + Théo' -> ['Kevin', 'Théo']."""
    if est_vide(texte):
        return []
    return [p for p in (normaliser_espaces(x) for x in re.split(r"[+,&/]", str(texte))) if p]


# ---------------------------------------------------------------------------
# Nombres
# ---------------------------------------------------------------------------

def parse_nombre_fr(valeur) -> float | None:
    """'8 330€', '1 470,00 €', '~2150', '2,5 h', '5.5%' -> float. None si illisible."""
    if est_vide(valeur) or isinstance(valeur, bool):
        return None
    if isinstance(valeur, numbers.Real):
        return float(valeur)
    texte = str(valeur)
    texte = texte.replace("€", "").replace("~", "").replace("%", "")
    texte = re.sub(r"(?i)\s*h\s*$", "", texte.strip())
    texte = re.sub(r"[\s  ]", "", texte).replace(",", ".")
    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", texte):
        return None
    return float(texte)


def parse_montant(valeur) -> float | None:
    nombre = parse_nombre_fr(valeur)
    return None if nombre is None else round(nombre, 2)


def parse_pourcentage(valeur) -> float | None:
    """Valeur exprimée en pourcentage ('5,5%', '25,0%', '8') -> nombre en % (5.5, 25.0, 8.0)."""
    nombre = parse_nombre_fr(valeur)
    return None if nombre is None else round(nombre, 2)


def parse_tva(valeur) -> tuple[float | None, bool | None]:
    """Taux en % : '5,5 RGE' -> (5.5, True) ; '10%' -> (10.0, False) ; '?' ou vide -> (None, None)."""
    if est_vide(valeur):
        return None, None
    texte = str(valeur).strip()
    rge = re.search(r"(?i)\bRGE\b", texte) is not None
    nombre = parse_nombre_fr(re.sub(r"(?i)\bRGE\b", "", texte))
    if nombre is None:
        return None, None
    taux = nombre * 100 if 0 < nombre < 1 else nombre  # une fraction (0.2) est ramenée en %
    return round(taux, 2), rge


def parse_oui_non(valeur) -> bool | None:
    cle = cle_texte(valeur)
    if cle in ("oui", "o", "yes", "vrai", "1"):
        return True
    if cle in ("non", "n", "no", "faux", "0"):
        return False
    return None


# ---------------------------------------------------------------------------
# Identifiants et statuts
# ---------------------------------------------------------------------------

def normaliser_numero(valeur, annee: int = ANNEE) -> str | None:
    """'D2', 'D2026-001', '2026/7' -> 'D2026-002', 'D2026-001', 'D2026-007'."""
    if est_vide(valeur):
        return None
    texte = re.sub(r"\s", "", str(valeur)).upper()
    for motif in (r"D(?P<a>\d{4})-(?P<n>\d{1,4})", r"D(?P<n>\d{1,4})", r"(?P<a>\d{4})/(?P<n>\d{1,4})"):
        m = re.fullmatch(motif, texte)
        if m:
            an = int(m.groupdict().get("a") or annee)
            return f"D{an}-{int(m.group('n')):03d}"
    return None


def normaliser_statut(valeur) -> tuple[str, int | None]:
    """Renvoie (statut du contrat, nombre de relances lu dans le statut ou None).

    'signé'/'SIGNE'/'ok' -> signe ; 'envoyé'/'en attente'/'relancé 2x' -> envoye ;
    'perdu' -> refuse ; 'à refaire' -> brouillon ; vide ou inconnu -> inconnu.
    'relancé 2x' renvoie aussi 2 (la relance n'est pas un statut).
    """
    if est_vide(valeur):
        return "inconnu", None
    cle = re.sub(r"\s+", " ", sans_accents(str(valeur)).lower().strip())
    m = re.fullmatch(r"relance(?:e|s|es)?(?: (\d+) ?x?)?", cle)
    if m:
        return "envoye", int(m.group(1)) if m.group(1) else None
    return _STATUTS_BRUTS.get(cle, "inconnu"), None


def parse_relances(valeur) -> int | None:
    """Colonne « relance » : '2' -> 2, 'x' / 'oui' -> 1, vide ou illisible -> None."""
    if est_vide(valeur):
        return None
    cle = cle_texte(valeur)
    if cle in ("x", "oui"):
        return 1
    nombre = parse_nombre_fr(valeur)
    if nombre is not None and nombre >= 0 and float(nombre).is_integer():
        return int(nombre)
    return None


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_MOTIFS_DATE = (
    (r"(?P<a>\d{4})-(?P<m>\d{1,2})-(?P<j>\d{1,2})", None),
    (r"(?P<a>\d{4})(?P<m>\d{2})(?P<j>\d{2})", None),
    (r"(?P<j>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<a>\d{4})", None),
    (r"(?P<j>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<a>\d{2})", 2000),
    (r"(?P<j>\d{1,2})[/.-](?P<m>\d{1,2})", "annee"),
)


def format_date(valeur) -> str | None:
    """Décrit la forme de la date brute : 'excel', 'jj/mm/aaaa', 'jj/mm', 'jj-mm-aa'…"""
    if est_vide(valeur):
        return None
    if isinstance(valeur, (datetime, date)):
        return "excel"
    texte = str(valeur).strip()
    forme = re.sub(r"\d{4}", "aaaa", texte)
    forme = re.sub(r"\d{1,2}", "nn", forme)
    return forme


def parse_date(valeur, annee: int = ANNEE) -> date | None:
    """Date Excel, 'jj/mm/aaaa', 'jj/mm' (année par défaut), 'jj-mm-aa', 'aaaammjj', ISO."""
    if est_vide(valeur):
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()
    for motif, siecle in _MOTIFS_DATE:
        m = re.fullmatch(motif, texte)
        if not m:
            continue
        if siecle == "annee":
            an = annee
        elif siecle:
            an = siecle + int(m.group("a"))
        else:
            an = int(m.group("a"))
        try:
            return date(an, int(m.group("m")), int(m.group("j")))
        except ValueError:
            return None
    return None


def date_inversion_possible(jour: date) -> bool:
    """Vrai si jour et mois peuvent avoir été inversés (jour <= 12 et jour != mois)."""
    return jour.day <= 12 and jour.day != jour.month


def parse_semaine(valeur) -> int | None:
    """'S12' -> 12."""
    if est_vide(valeur):
        return None
    m = re.fullmatch(r"[Ss]?\s*(\d{1,2})", str(valeur).strip())
    if not m:
        return None
    semaine = int(m.group(1))
    return semaine if 1 <= semaine <= 53 else None


def parse_jour(valeur) -> int | None:
    """'lun', 'lundi', 'Mardi', 'mar' -> numéro ISO du jour (1 = lundi)."""
    cle = cle_texte(valeur)
    if not cle or len(cle) < 3:
        return None
    return _JOURS.get(cle[:3])


def nom_jour(valeur) -> str | None:
    """'lun', 'lundi', 'Mardi' -> 'lundi', 'mardi'."""
    numero = parse_jour(valeur)
    return None if numero is None else NOMS_JOURS[numero]


def identifiant(prefixe: str, numero: int) -> str:
    """('CLI', 7) -> 'CLI-007'."""
    return f"{prefixe}-{numero:03d}"


def date_iso_semaine(annee: int, semaine: int | None, jour: int | None) -> date | None:
    if semaine is None or jour is None:
        return None
    try:
        return date.fromisocalendar(annee, semaine, jour)
    except ValueError:
        return None
