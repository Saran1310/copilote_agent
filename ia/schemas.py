"""Ce que le LLM extrait d'une note de chantier.

C'est un format interne à l'IA. Les entrées et sorties de l'API (contrat §4) sont dans
api/schemas.py (P4) : ne pas les recopier ici.

Le LLM ne donne ni prix, ni TVA, ni référence produit : le code les trouve dans le graphe.
Aucun champ n'a de valeur par défaut : le LLM doit écrire null ou "inconnu" quand la note
ne dit rien.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Ouvrage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texte_source: str = Field(description="Passage de la note qui décrit l'ouvrage, recopié tel quel")
    type: Literal["fenetre", "porte_fenetre", "baie_coulissante", "baie_galandage", "porte_entree",
                  "volet_roulant", "volet_battant", "agencement", "autre"]
    quantite: Optional[int] = Field(description="null si le nombre n'est pas donné")
    materiau: Literal["pvc", "alu", "bois", "inconnu"]
    vantaux: Optional[int]
    motorisation: Literal["electrique", "solaire", "manuelle", "inconnu"]
    forme_speciale: Optional[str] = Field(description="Ex. cintrée, trapèze ; null si forme standard")
    dimensions_cm: list[int] = Field(description="Nombres dans l'ordre de la note ; vide si absents")
    couleur: Optional[str]
    piece: Optional[str]
    depose: bool = Field(description="true si la note parle de déposer l'ancien ouvrage")


class ChantierExtrait(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_nom: Optional[str] = Field(description="Nom du client, même cité seul : « visite Gaudin », « SCI Tilleuls »")
    ville: Optional[str]
    type_logement: Literal["maison", "appartement", "immeuble", "local_commercial", "inconnu"] = Field(
        description="immeuble si la note parle de plusieurs logements ou d'une copropriété")
    partie_commerciale: bool = Field(description="true si une partie au moins est un local professionnel")
    annee_construction: Optional[int]
    etage: Optional[int] = Field(description="0 pour un rez-de-chaussée")
    ascenseur: Optional[bool]
    hyper_centre_abf: Optional[bool] = Field(description="Hyper-centre ou secteur Bâtiments de France")
    budget_max: Optional[int] = Field(description="En euros")
    delai: Optional[str] = Field(description="Délai souhaité, tel qu'écrit")


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chantier: ChantierExtrait
    ouvrages: list[Ouvrage]
    points_a_verifier: list[str] = Field(description="Doutes, manques et questions, une phrase chacun")
