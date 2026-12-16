"""Configuration lue dans les variables d'environnement (contrat, section 6).

Aucune valeur secrète ici : les vraies valeurs vont dans `.env`, jamais commité.
"""

import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
# Chemin de la base SQLite de P1 ; vide = data/clean/ateliers_michel.db
DB_PATH = os.getenv("DB_PATH", "")
NEO4J_URI = os.getenv("NEO4J_URI", "")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "")

# Origines autorisées par CORS : URL du front en local et en ligne, séparées par des virgules.
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
    if o.strip()
]
