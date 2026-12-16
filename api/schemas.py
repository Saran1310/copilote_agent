"""Schémas d'entrée et de sortie de l'API (contrat du groupe, section 4).

Les montants sont des Decimal : Pydantic les sérialise en chaînes décimales
("572.50"), comme le veut la décision du §5 sur le format des montants.
"""

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class StatutDevis(str, Enum):
    brouillon = "brouillon"
    a_valider = "a_valider"
    envoye = "envoye"
    signe = "signe"
    refuse = "refuse"
    inconnu = "inconnu"


# --- Erreurs -----------------------------------------------------------------

class DetailErreur(BaseModel):
    code: str
    message: str


class Erreur(BaseModel):
    erreur: DetailErreur


# --- Santé -------------------------------------------------------------------

class Sante(BaseModel):
    statut: str = Field(description="`ok` si l'API répond")
    mode: str = Field(description="`complet` si base, graphe et LLM sont prêts, sinon `partiel`")
    base: str = Field(description="`ok` ou `indisponible` (base non générée)")
    graphe: str = Field(description="`ok` ou `erreur`")
    llm: str = Field(description="`branche`, `non_configure` (clé ou fournisseur manquant) ou `fictif` (IA absente)")


# --- Tableau de bord et devis --------------------------------------------------

class DevisResume(BaseModel):
    id: str
    client: str
    statut: StatutDevis
    total_ht: Optional[Decimal] = None
    date_envoi: Optional[date] = None


class TableauDeBord(BaseModel):
    periode: str
    nb_devis: int
    par_statut: dict[StatutDevis, int]
    taux_signature: Optional[Decimal] = Field(description="signés / (signés + refusés) ; null si aucun devis décidé")
    ca_signe_ht: Decimal
    ca_prevu_ht: Decimal = Field(description="somme des total_ht des devis envoyés, non pondérée")
    derniers_devis: list[DevisResume]


class ClientRef(BaseModel):
    id: str
    nom: str


class ChantierRef(BaseModel):
    id: str
    ville: Optional[str] = None
    annee_construction: Optional[int] = None
    logement_plus_2_ans: Optional[bool] = None
    depose_totale: Optional[bool] = None


class LigneDevis(BaseModel):
    id: Optional[int] = Field(None, description="Identifiant de la ligne, à renvoyer dans les corrections de validation")
    type_ligne: str = Field(description="`produit` ou `pose`")
    produit_ref: Optional[str] = None
    designation: str
    quantite: Optional[Decimal] = None
    unite: Optional[str] = None
    prix_unitaire_ht: Optional[Decimal] = None
    remise_pct: Decimal = Decimal("0")
    accord_id: Optional[str] = None
    taux_tva: Optional[Decimal] = None
    total_ht: Optional[Decimal] = None


class Totaux(BaseModel):
    total_ht: Optional[Decimal] = None
    total_tva: Optional[Decimal] = Field(None, description="null si le taux de TVA est inconnu")
    total_ttc: Optional[Decimal] = None


class RegleAppliquee(BaseModel):
    id: str
    libelle: str
    source: str


class DevisDetail(BaseModel):
    id: str
    statut: StatutDevis
    client: ClientRef
    chantier: ChantierRef
    lignes: list[LigneDevis]
    totaux: Totaux
    regles_appliquees: list[RegleAppliquee]
    mentions_obligatoires: list[str]
    points_a_verifier: list[str]
    duree_ms: Optional[int] = None


# --- Pré-devis et validation ----------------------------------------------------

class PreDevisEntree(BaseModel):
    notes: str = Field(min_length=1, description="Notes de chantier, texte libre")
    client_id: Optional[str] = None
    chantier_id: Optional[str] = None


class Decision(str, Enum):
    valide = "valide"
    rejete = "rejete"


class LigneCorrigee(BaseModel):
    """Une ligne corrigée par Bruno. `id` désigne la ligne sans ambiguïté ;
    `produit_ref` seul reste accepté (deux lignes du même produit ne se distinguent alors pas)."""
    id: Optional[int] = None
    produit_ref: Optional[str] = None
    quantite: Decimal = Field(gt=0)

    @model_validator(mode="after")
    def _id_ou_produit_ref(self):
        if self.id is None and not self.produit_ref:
            raise ValueError("indiquer l'id de la ligne (ou à défaut son produit_ref)")
        return self


class ValidationEntree(BaseModel):
    decision: Decision
    lignes: list[LigneCorrigee] = Field(default_factory=list)
    valide_par: str = Field(min_length=1)
    duree_validation_ms: Optional[int] = Field(
        None, ge=0, description="Temps de relecture de Bruno, mesuré par le front (preuve du gain)")


# --- Questions au référentiel -----------------------------------------------------

class TypeSource(str, Enum):
    regle = "regle"
    produit = "produit"
    accord = "accord"
    fournisseur = "fournisseur"
    document = "document"


class Source(BaseModel):
    type: TypeSource
    id: str
    libelle: str
    extrait: str
    fichier: Optional[str] = None
    page_ou_ligne: Optional[str] = None


class QuestionEntree(BaseModel):
    question: str = Field(min_length=1)


class Reponse(BaseModel):
    reponse: str
    sources: list[Source]
    trouve: bool


# --- Alertes et brief ---------------------------------------------------------------

class TypeAlerte(str, Enum):
    accord_expire = "accord_expire"
    hors_accord = "hors_accord"
    devis_sans_reponse = "devis_sans_reponse"


class Niveau(str, Enum):
    info = "info"
    attention = "attention"
    urgent = "urgent"


class Cible(BaseModel):
    type: str
    id: str


class Alerte(BaseModel):
    id: str
    type: TypeAlerte
    niveau: Niveau
    message: str
    cible: Cible
    date_echeance: Optional[date] = None
    date_envoi: Optional[date] = Field(None, description="Pour `devis_sans_reponse` : date d'envoi du devis")


class Brief(BaseModel):
    date: date
    texte: str
    alertes: list[Alerte]
    devis_a_valider: list[DevisResume]
