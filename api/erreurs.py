"""Format d'erreur unique du contrat :

    { "erreur": { "code": "DEVIS_INTROUVABLE", "message": "..." } }
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErreurAPI(Exception):
    def __init__(self, statut_http: int, code: str, message: str):
        self.statut_http = statut_http
        self.code = code
        self.message = message


def corps(code: str, message: str) -> dict:
    return {"erreur": {"code": code, "message": message}}


CODES_HTTP = {404: "ROUTE_INTROUVABLE", 405: "METHODE_NON_AUTORISEE"}


def installer(app: FastAPI) -> None:
    @app.exception_handler(ErreurAPI)
    async def _erreur_api(_: Request, exc: ErreurAPI):
        return JSONResponse(status_code=exc.statut_http, content=corps(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'] if p != 'body')} : {e['msg']}" for e in exc.errors()
        )
        return JSONResponse(status_code=422, content=corps("ENTREE_INVALIDE", details))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = CODES_HTTP.get(exc.status_code, "ERREUR_HTTP")
        return JSONResponse(status_code=exc.status_code, content=corps(code, str(exc.detail)))
