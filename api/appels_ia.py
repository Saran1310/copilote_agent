"""Appels à l'IA de P3 (ticket #52), avec le délai et les erreurs du contrat.

- POST /api/pre-devis -> ia.agent.pre_devis(notes, client_id, chantier_id)
- POST /api/questions -> ia.rag.repondre(question)

Tant que P3 n'a pas livré ia/agent.py ou ia/rag.py, la route renvoie l'exemple
du contrat (api/fictif.py) : le front continue de fonctionner.

Erreurs (contrat §4) :
- plus de 60 s, ou LLMDelaiDepasse -> 504 LLM_DELAI_DEPASSE
- LLMNonConfigure (clé absente ou refusée) -> 503 LLM_NON_CONFIGURE
- autre LLMErreur -> 502 LLM_ERREUR
"""

from __future__ import annotations

import importlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as DelaiFutur

from api import donnees, fictif
from api.erreurs import ErreurAPI

DELAI_MAX_S = 60

# Pool partagé : un `with ThreadPoolExecutor()` attendrait la fin de l'appel
# avant de rendre la main, et le délai ne servirait à rien.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ia")


def module_ia(nom: str):
    """Le module de P3 s'il existe, sinon None (pas encore livré)."""
    try:
        return importlib.import_module(nom)
    except ModuleNotFoundError as e:
        if e.name == nom:
            return None
        raise


def executer(fonction, *args, **kwargs):
    """Lance l'appel à l'IA et traduit délai et erreurs au format du contrat."""
    from ia.llm import LLMDelaiDepasse, LLMErreur, LLMNonConfigure

    futur = _POOL.submit(fonction, *args, **kwargs)
    try:
        return futur.result(timeout=DELAI_MAX_S)
    except (DelaiFutur, LLMDelaiDepasse):
        raise ErreurAPI(504, "LLM_DELAI_DEPASSE",
                        f"L'IA n'a pas répondu en moins de {DELAI_MAX_S} s. Réessayer dans un instant.")
    except LLMNonConfigure as e:
        raise ErreurAPI(503, "LLM_NON_CONFIGURE", str(e))
    except LLMErreur as e:
        raise ErreurAPI(502, "LLM_ERREUR", str(e))
    except ValueError as e:
        # ex. « La note de chantier est vide. »
        raise ErreurAPI(422, "ENTREE_INVALIDE", str(e))


POINT_EXEMPLE = ("Pré-devis d'exemple : l'IA n'est pas encore branchée, "
                 "ce chiffrage ne vient pas de vos notes.")


def pre_devis(notes: str, client_id: str | None, chantier_id: str | None) -> dict:
    """Prépare le pré-devis (agent de P3, ou exemple du contrat), l'enregistre en
    `a_valider` et le renvoie tel qu'il est en base, avec son numéro définitif."""
    agent = module_ia("ia.agent")
    if agent is None:
        devis = fictif.copie(fictif.PRE_DEVIS)
        devis["points_a_verifier"].insert(0, POINT_EXEMPLE)
    else:
        debut = time.perf_counter()
        devis = executer(agent.pre_devis, notes, client_id=client_id, chantier_id=chantier_id)
        # Chronomètre du gain (contrat : duree_ms), si l'agent ne l'a pas mesuré.
        devis.setdefault("duree_ms", round((time.perf_counter() - debut) * 1000))
    devis_id = donnees.enregistrer_pre_devis(devis, notes)
    return donnees.detail_devis(devis_id)


def repondre(question: str) -> dict:
    rag = module_ia("ia.rag")
    if rag is None:
        return fictif.copie(fictif.REPONSE_QUESTION)
    return executer(rag.repondre, question)


def etat() -> str:
    """Pour /api/sante, sans appeler le LLM (ce serait payant à chaque visite) :
    - `fictif` : l'IA de P3 est absente, l'API renvoie l'exemple du contrat ;
    - `non_configure` : l'IA est là mais LLM_PROVIDER est inconnu ou LLM_API_KEY vide
      (pré-devis et questions répondraient 503) ;
    - `branche` : l'IA est là et configurée."""
    if not (module_ia("ia.agent") or module_ia("ia.rag")):
        return "fictif"
    llm = module_ia("ia.llm")
    fournisseur = (os.getenv("LLM_PROVIDER") or "claude").strip().lower()
    if llm is None or fournisseur not in getattr(llm, "FOURNISSEURS", {}) or not (os.getenv("LLM_API_KEY") or "").strip():
        return "non_configure"
    return "branche"
