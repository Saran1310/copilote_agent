"""API du copilote des Ateliers Michel (contrat du groupe, section 4).

Lancement, depuis la racine du dépôt :
    uvicorn api.main:app --reload
Documentation OpenAPI : http://localhost:8000/docs
"""

from typing import Optional

from fastapi import APIRouter, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from api import config, erreurs, fictif, graphe
from api.erreurs import ErreurAPI
from api.schemas import (
    Alerte, Brief, DevisDetail, DevisResume, Erreur, PreDevisEntree, QuestionEntree,
    Reponse, Sante, StatutDevis, TableauDeBord, ValidationEntree,
)

app = FastAPI(
    title="Copilote des Ateliers Michel",
    description="API du copilote de Bruno. Réponses fictives du contrat tant que la base, "
                "le graphe et le LLM ne sont pas branchés.",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
erreurs.installer(app)

router = APIRouter(prefix="/api")
ERREURS = {404: {"model": Erreur}, 422: {"model": Erreur}}


@router.get("/sante", response_model=Sante, tags=["déploiement"])
def sante():
    return {"statut": "ok", "mode": "fictif",
            "base": "non_branchee", "graphe": graphe.etat(), "llm": "non_branche"}


@router.get("/tableau-de-bord", response_model=TableauDeBord, tags=["3 · tableau de bord"])
def tableau_de_bord(annee: Optional[int] = Query(None, ge=2000, le=2100)):
    tdb = fictif.copie(fictif.TABLEAU_DE_BORD)
    if annee is not None:
        tdb["periode"] = str(annee)
    return tdb


@router.get("/devis", response_model=list[DevisResume], tags=["3 · tableau de bord"])
def lister_devis(statut: Optional[StatutDevis] = None):
    devis = fictif.copie(fictif.DEVIS)
    if statut is not None:
        devis = [d for d in devis if d["statut"] == statut.value]
    return devis


@router.get("/devis/{devis_id}", response_model=DevisDetail, responses=ERREURS,
            tags=["1 · pré-devis"])
def detail_devis(devis_id: str):
    if devis_id != fictif.PRE_DEVIS["id"]:
        raise ErreurAPI(404, "DEVIS_INTROUVABLE", f"Le devis {devis_id} n'existe pas.")
    return fictif.copie(fictif.PRE_DEVIS)


@router.post("/pre-devis", response_model=DevisDetail, status_code=201, responses=ERREURS,
             tags=["1 · pré-devis"])
def pre_devis(entree: PreDevisEntree):
    return fictif.copie(fictif.PRE_DEVIS)


@router.post("/devis/{devis_id}/validation", response_model=DevisDetail, responses=ERREURS,
             tags=["1 · pré-devis"])
def valider_devis(devis_id: str, entree: ValidationEntree):
    if devis_id != fictif.PRE_DEVIS["id"]:
        raise ErreurAPI(404, "DEVIS_INTROUVABLE", f"Le devis {devis_id} n'existe pas.")
    devis = fictif.copie(fictif.PRE_DEVIS)
    devis["statut"] = "envoye" if entree.decision.value == "valide" else "refuse"
    return devis


@router.post("/questions", response_model=Reponse, responses=ERREURS,
             tags=["2 · question au référentiel"])
def poser_question(entree: QuestionEntree):
    return fictif.copie(fictif.REPONSE_QUESTION)


@router.get("/alertes", response_model=list[Alerte], tags=["4 · alertes"])
def alertes():
    return fictif.copie(fictif.ALERTES)


@router.get("/brief", response_model=Brief, tags=["5 · brief du matin"])
def brief():
    return fictif.copie(fictif.BRIEF)


app.include_router(router)
