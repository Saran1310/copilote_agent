"""Le seul endroit du projet qui appelle un LLM.

Le fournisseur, la clé et le modèle viennent de LLM_PROVIDER, LLM_API_KEY et LLM_MODEL
(fichier .env, jamais commité). Pour ajouter un fournisseur : écrire une fonction comme
_appeler_claude et la déclarer dans FOURNISSEURS.
"""

import os
import time
from contextlib import contextmanager
from typing import TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv()

# Le contrat (§4) demande une réponse en moins de 60 s : 2 essais de 25 s au plus.
DELAI_PAR_ESSAI_S = 25
NOUVEAUX_ESSAIS = 1
MODELE_CLAUDE = "claude-opus-5-5"
MODELE_GEMINI = "gemini-3.5-flash-lite"
MODELE_GROQ = "openai/gpt-oss-120b"
URL_GROQ = "https://api.groq.com/openai/v1/chat/completions"
# Modèles pour lesquels l'API peut passer à un autre modèle en cas de refus à tort.
CLAUDE_AVEC_REPLI = ("claude-opus-5-5", "claude-sonnet-5-5")

Sortie = TypeVar("Sortie", bound=BaseModel)


class LLMErreur(Exception):
    """L'appel au LLM a échoué."""


class LLMNonConfigure(LLMErreur):
    """Variable absente ou fausse dans le .env."""


class LLMDelaiDepasse(LLMErreur):
    """Pas de réponse à temps : l'API répond 504 LLM_DELAI_DEPASSE (contrat §4)."""


def appeler_llm(consigne: str, message: str, format_sortie: type[Sortie]) -> Sortie:
    """Envoie `message` au LLM et rend une instance validée de `format_sortie`."""
    fournisseur = (os.getenv("LLM_PROVIDER") or "claude").strip().lower()
    if fournisseur not in FOURNISSEURS:
        raise LLMNonConfigure(f"LLM_PROVIDER « {fournisseur} » inconnu, attendu : {', '.join(FOURNISSEURS)}")
    cle = (os.getenv("LLM_API_KEY") or "").strip()
    if not cle:
        raise LLMNonConfigure("LLM_API_KEY est vide : la renseigner dans le fichier .env")
    modele = (os.getenv("LLM_MODEL") or "").strip()
    return FOURNISSEURS[fournisseur](cle, modele, consigne, message, format_sortie)


def _client_claude(cle):
    import anthropic

    return anthropic.Anthropic(api_key=cle, timeout=DELAI_PAR_ESSAI_S, max_retries=NOUVEAUX_ESSAIS)


def _appeler_claude(cle, modele, consigne, message, format_sortie):
    import anthropic

    modele = modele or MODELE_CLAUDE
    repli = {}
    if modele in CLAUDE_AVEC_REPLI:
        repli = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        reponse = _client_claude(cle).beta.messages.parse(
            model=modele,
            max_tokens=16000,
            system=consigne,
            messages=[{"role": "user", "content": message}],
            output_config={"effort": "medium"},
            output_format=format_sortie,
            **repli,
        )
    except anthropic.APITimeoutError as e:
        raise LLMDelaiDepasse("Le LLM n'a pas répondu à temps.") from e
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        raise LLMNonConfigure("LLM_API_KEY est refusée par le fournisseur.") from e
    except anthropic.NotFoundError as e:
        raise LLMNonConfigure(f"LLM_MODEL « {modele} » introuvable.") from e
    except anthropic.RateLimitError as e:
        raise LLMErreur("Limite d'appels au LLM atteinte, réessayer plus tard.") from e
    except anthropic.APIStatusError as e:
        raise LLMErreur(f"Erreur {e.status_code} du LLM : {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMErreur("Connexion au LLM impossible.") from e
    except ValidationError as e:
        raise LLMErreur("La réponse du LLM ne suit pas le format demandé.") from e

    if reponse.stop_reason != "end_turn" or reponse.parsed_output is None:
        raise LLMErreur(f"Réponse du LLM inutilisable (arrêt : {reponse.stop_reason}).")
    return reponse.parsed_output


@contextmanager
def _client_gemini(cle):
    import httpx2
    from google import genai
    from google.genai import types

    # La bibliothèque ne ferme pas un client HTTP qu'on lui donne : c'est à nous de le faire.
    with httpx2.Client() as http:
        yield genai.Client(api_key=cle, http_options=types.HttpOptions(
            timeout=DELAI_PAR_ESSAI_S * 1000,  # en millisecondes
            httpx_client=http,
            retry_options=types.HttpRetryOptions(attempts=1 + NOUVEAUX_ESSAIS)))


def _appeler_gemini(cle, modele, consigne, message, format_sortie):
    import httpx2
    from google.genai import errors, types

    modele = modele or MODELE_GEMINI
    try:
        with _client_gemini(cle) as client:
            reponse = client.models.generate_content(
                model=modele,
                contents=message,
                config=types.GenerateContentConfig(
                    system_instruction=consigne,
                    response_mime_type="application/json",
                    response_json_schema=format_sortie.model_json_schema(),
                    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                ),
            )
    except httpx2.TimeoutException as e:
        raise LLMDelaiDepasse("Le LLM n'a pas répondu à temps.") from e
    except httpx2.HTTPError as e:
        raise LLMErreur("Connexion au LLM impossible.") from e
    except errors.APIError as e:
        if e.code == 504:
            raise LLMDelaiDepasse("Le LLM n'a pas répondu à temps.") from e
        if e.code in (401, 403) or "API key" in (e.message or ""):
            raise LLMNonConfigure("LLM_API_KEY est refusée par le fournisseur.") from e
        if e.code == 404:
            raise LLMNonConfigure(f"LLM_MODEL « {modele} » introuvable.") from e
        if e.code == 429:
            raise LLMErreur("Limite d'appels au LLM atteinte, réessayer plus tard.") from e
        raise LLMErreur(f"Erreur {e.code} du LLM : {e.message}") from e

    arret = reponse.candidates[0].finish_reason if reponse.candidates else None
    if arret != types.FinishReason.STOP or not reponse.text:
        raise LLMErreur(f"Réponse du LLM inutilisable (arrêt : {arret}).")
    try:
        return format_sortie.model_validate_json(reponse.text)
    except ValidationError as e:
        raise LLMErreur("La réponse du LLM ne suit pas le format demandé.") from e


def _client_groq(cle):
    import httpx2

    return httpx2.Client(headers={"Authorization": f"Bearer {cle}"}, timeout=DELAI_PAR_ESSAI_S)


def _appeler_groq(cle, modele, consigne, message, format_sortie):
    import httpx2

    modele = modele or MODELE_GROQ
    corps = {
        "model": modele,
        "reasoning_effort": "medium",
        "temperature": 0,  # la même note doit donner le même devis
        "messages": [{"role": "system", "content": consigne}, {"role": "user", "content": message}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": format_sortie.__name__, "strict": True, "schema": format_sortie.model_json_schema()}},
    }
    try:
        with _client_groq(cle) as client:
            for essai in range(1 + NOUVEAUX_ESSAIS):
                dernier = essai == NOUVEAUX_ESSAIS
                try:
                    reponse = client.post(URL_GROQ, json=corps)
                except httpx2.TimeoutException:
                    if dernier:
                        raise
                    continue
                if dernier or (reponse.status_code != 429 and reponse.status_code < 500):
                    break
                time.sleep(1)
    except httpx2.TimeoutException as e:
        raise LLMDelaiDepasse("Le LLM n'a pas répondu à temps.") from e
    except httpx2.HTTPError as e:
        raise LLMErreur("Connexion au LLM impossible.") from e

    code = reponse.status_code
    if code == 504:
        raise LLMDelaiDepasse("Le LLM n'a pas répondu à temps.")
    if code in (401, 403):
        raise LLMNonConfigure("LLM_API_KEY est refusée par le fournisseur.")
    if code == 404:
        raise LLMNonConfigure(f"LLM_MODEL « {modele} » introuvable.")
    if code == 429:
        raise LLMErreur("Limite d'appels au LLM atteinte, réessayer plus tard.")
    if code != 200:
        raise LLMErreur(f"Erreur {code} du LLM.")
    try:
        choix = reponse.json()["choices"][0]
        arret, texte = choix["finish_reason"], choix["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMErreur("Réponse du LLM illisible.") from e
    if arret != "stop" or not texte:
        raise LLMErreur(f"Réponse du LLM inutilisable (arrêt : {arret}).")
    try:
        return format_sortie.model_validate_json(texte)
    except ValidationError as e:
        raise LLMErreur("La réponse du LLM ne suit pas le format demandé.") from e


FOURNISSEURS = {"claude": _appeler_claude, "gemini": _appeler_gemini, "groq": _appeler_groq}
