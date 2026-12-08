"""Configuration commune de la connexion Neo4j.

Les identifiants sont lus exclusivement dans les variables d'environnement
NEO4J_URI, NEO4J_USER et NEO4J_PASSWORD. Un fichier .env placé à la racine
du projet est chargé automatiquement (python-dotenv) ; les variables déjà
définies dans l'environnement restent prioritaires.

Aucune valeur par défaut n'est fournie : si une variable manque, une
ConfigurationError explicite est levée.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"

REQUIRED_VARIABLES = ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD")


class ConfigurationError(RuntimeError):
    """Configuration Neo4j absente ou incomplète."""


load_dotenv(ENV_FILE, override=False)


def get_neo4j_settings():

    """Return (uri, user, password) or raise ConfigurationError."""

    missing = [
        name for name in REQUIRED_VARIABLES
        if not (os.environ.get(name) or "").strip()
    ]

    if missing:
        raise ConfigurationError(
            "Configuration Neo4j incomplète : variable(s) d'environnement "
            f"manquante(s) : {', '.join(missing)}. "
            f"Copiez {PROJECT_ROOT / '.env.example'} vers {ENV_FILE} "
            "et renseignez les valeurs, ou exportez ces variables avant "
            "de lancer le programme."
        )

    return (
        os.environ["NEO4J_URI"].strip(),
        os.environ["NEO4J_USER"].strip(),
        # The password is used as-is (no strip: spaces may be significant).
        os.environ["NEO4J_PASSWORD"],
    )


def create_neo4j_driver():

    """Create a Neo4j driver from the environment configuration."""

    uri, user, password = get_neo4j_settings()

    return GraphDatabase.driver(uri, auth=(user, password))
