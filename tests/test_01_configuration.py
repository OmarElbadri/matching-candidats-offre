"""Configuration : variables d'environnement et garde-fous d'isolement.

Ces tests n'ouvrent aucune connexion à la production.
"""

import os
import subprocess
import sys

import pytest

from app.config import (
    REQUIRED_VARIABLES,
    ConfigurationError,
    get_neo4j_settings,
)
from tests import safety
from tests.conftest import PRODUCTION_SETTINGS, PROJECT_ROOT, REFUSAL_CODE


FAKE = {
    "NEO4J_URI": "bolt://exemple.invalid:7687",
    "NEO4J_USER": "utilisateur-fictif",
    "NEO4J_PASSWORD": " mot de passe fictif ",
}


@pytest.fixture
def fake_environment(monkeypatch):

    for name, value in FAKE.items():
        monkeypatch.setenv(name, value)


def test_settings_are_read_from_environment(fake_environment):

    uri, user, password = get_neo4j_settings()
    assert uri == FAKE["NEO4J_URI"]
    assert user == FAKE["NEO4J_USER"]
    # The password is kept as-is (spaces may be significant).
    assert password == FAKE["NEO4J_PASSWORD"]


@pytest.mark.parametrize("missing", REQUIRED_VARIABLES)
def test_missing_variable_is_refused(fake_environment, monkeypatch, missing):

    monkeypatch.delenv(missing)
    with pytest.raises(ConfigurationError) as error:
        get_neo4j_settings()
    assert missing in str(error.value)


@pytest.mark.parametrize("missing", REQUIRED_VARIABLES)
def test_blank_variable_is_refused(fake_environment, monkeypatch, missing):

    monkeypatch.setenv(missing, "   ")
    with pytest.raises(ConfigurationError):
        get_neo4j_settings()


def test_error_message_never_contains_secrets(monkeypatch):

    monkeypatch.setenv("NEO4J_PASSWORD", "valeur-secrete-fictive")
    monkeypatch.delenv("NEO4J_URI")
    with pytest.raises(ConfigurationError) as error:
        get_neo4j_settings()
    assert "valeur-secrete-fictive" not in str(error.value)


@pytest.mark.parametrize("uri_a, uri_b, same", [
    ("bolt://localhost:7687", "neo4j://127.0.0.1:7687", True),
    ("bolt://localhost", "bolt://127.0.0.1:7687", True),       # default port
    ("bolt://LOCALHOST:7687", "bolt://[::1]:7687", True),
    ("localhost:7687", "bolt://localhost:7687", True),          # no scheme
    ("bolt://localhost:7689", "bolt://localhost:7687", False),  # other port
    ("bolt://exemple.invalid:7687", "bolt://localhost:7687", False),
])
def test_same_endpoint(uri_a, uri_b, same):

    assert safety.same_endpoint(uri_a, uri_b) is same


def test_suite_refuses_to_start_on_production_uri(tmp_path):

    """A run whose test URI is the production URI stops before any test."""

    env = dict(os.environ)
    env.update({
        "NEO4J_URI": "bolt://production.invalid:7687",
        "NEO4J_USER": "neo4j",
        "NEO4J_PASSWORD": "fictif",
        # Same host and port, written differently.
        "TEST_NEO4J_URI": "neo4j://PRODUCTION.invalid",
        "TEST_NEO4J_USER": "neo4j",
        "TEST_NEO4J_PASSWORD": "fictif",
    })
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q",
         "-p", "no:cacheprovider", "tests/test_01_configuration.py"],
        cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode == REFUSAL_CODE, output
    assert "REFUS DE DÉMARRER LES TESTS" in output


def test_test_configuration_is_distinct_from_production(test_settings):

    for production in PRODUCTION_SETTINGS:
        assert not safety.same_endpoint(test_settings["uri"], production["uri"])
    # The application now points to the test base.
    assert os.environ["NEO4J_URI"] == test_settings["uri"]
