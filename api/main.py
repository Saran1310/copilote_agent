"""API du copilote des Ateliers Michel (contrat du groupe, section 4).

Lancement, depuis la racine du dépôt :
    uvicorn api.main:app --reload
Documentation OpenAPI : http://localhost:8000/docs
"""

from typing import Optional

from fastapi import APIRouter, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from api import appels_ia, config, donnees, erreurs, fictif, graphe
from api.erreurs import ErreurAPI
from api.schemas import (
    Alerte, Brief, DevisDetail, DevisResume, Erreur, PreDevisEntree, QuestionEntree,
    Reponse, Sante, StatutDevis, TableauDeBord, ValidationEntree,
)

app = FastAPI(
    title="Copilote des Ateliers Michel",
    description="API du copilote de Bruno. Tableau de bord, devis et alertes lisent les vraies "
                "données ; pré-devis, validation, questions et brief restent fictifs (ticket #52).",
    version="0.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
erreurs.installer(app)

router = APIRouter(prefix="/api")
ERREURS = {404: {"model": Erreur}, 422: {"model": Erreur}, 503: {"model": Erreur}}
ERREURS_IA = {**ERREURS, 502: {"model": Erreur}, 504: {"model": Erreur}}


@router.get("/sante", response_model=Sante, tags=["déploiement"])
def sante():
    return {"statut": "ok", "mode": "partiel",
            "base": "ok" if donnees.base_disponible() else "indisponible",
            "graphe": graphe.etat(), "llm": appels_ia.etat()}


@router.get("/tableau-de-bord", response_model=TableauDeBord, responses=ERREURS,
            tags=["3 · tableau de bord"])
def tableau_de_bord(annee: Optional[int] = Query(None, ge=2000, le=2100,
                                                 description="Par défaut : l'année en cours")):
    return donnees.tableau_de_bord(annee)


@router.get("/devis", response_model=list[DevisResume], responses=ERREURS,
            tags=["3 · tableau de bord"])
def lister_devis(statut: Optional[StatutDevis] = None):
    return donnees.lister_devis(statut.value if statut else None)


@router.get("/devis/{devis_id}", response_model=DevisDetail, responses=ERREURS,
            tags=["1 · pré-devis"])
def detail_devis(devis_id: str):
    return donnees.detail_devis(devis_id)


@router.post("/pre-devis", response_model=DevisDetail, status_code=201, responses=ERREURS_IA,
             tags=["1 · pré-devis"])
def pre_devis(entree: PreDevisEntree):
    return appels_ia.pre_devis(entree.notes, entree.client_id, entree.chantier_id)


@router.post("/devis/{devis_id}/validation", response_model=DevisDetail, responses=ERREURS,
             tags=["1 · pré-devis"])
def valider_devis(devis_id: str, entree: ValidationEntree):
    if devis_id != fictif.PRE_DEVIS["id"]:
        raise ErreurAPI(404, "DEVIS_INTROUVABLE", f"Le devis {devis_id} n'existe pas.")
    devis = fictif.copie(fictif.PRE_DEVIS)
    devis["statut"] = "envoye" if entree.decision.value == "valide" else "refuse"
    return devis


@router.post("/questions", response_model=Reponse, responses=ERREURS_IA,
             tags=["2 · question au référentiel"])
def poser_question(entree: QuestionEntree):
    return appels_ia.repondre(entree.question)


@router.get("/alertes", response_model=list[Alerte], responses=ERREURS, tags=["4 · alertes"])
def alertes():
    return donnees.alertes()


@router.get("/brief", response_model=Brief, tags=["5 · brief du matin"])
def brief():
    return fictif.copie(fictif.BRIEF)


app.include_router(router)
