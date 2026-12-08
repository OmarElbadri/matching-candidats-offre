"""Configuration commune de la suite de tests TalentMatch.

Les tests utilisent exclusivement la base décrite par TEST_NEO4J_URI,
TEST_NEO4J_USER et TEST_NEO4J_PASSWORD (environnement ou .env.test).
Voir tests/safety.py pour les garde-fous qui empêchent tout test de
s'exécuter contre la base de production.

Déroulement :
  1. pytest_configure vérifie l'isolement, puis redirige NEO4J_URI,
     NEO4J_USER et NEO4J_PASSWORD vers la base de test AVANT que
     l'application ne soit importée ;
  2. la fixture prepared_graph reconstruit la base de test depuis
     data/graph_export.json (ou constate qu'elle est déjà identique) ;
  3. chaque test crée ses propres nœuds avec un identifiant temporaire
     ZZTEST_... et seuls ces nœuds sont supprimés à la fin du test.
"""

import os
import secrets
import subprocess
import sys

import pytest
from neo4j import READ_ACCESS, GraphDatabase

from tests import safety


PROJECT_ROOT = safety.PROJECT_ROOT
EXPORT_FILE = PROJECT_ROOT / "data" / "graph_export.json"
REFUSAL_CODE = 3

# Reserved prefix of every identifier created by the tests.
TEST_PREFIX = "ZZTEST_"
RUN_PREFIX = f"{TEST_PREFIX}{secrets.token_hex(3).upper()}_"

SETTINGS = safety.load_test_settings()
# Read before pytest_configure redirects NEO4J_* to the test base.
PRODUCTION_SETTINGS = safety.load_production_settings()

# Without a test configuration, the application must not be able to reach
# any real database even if it were imported by mistake.
UNCONFIGURED_URI = "bolt://base-de-test-non-configuree.invalid:1"


def pytest_configure(config):

    if SETTINGS is None:
        os.environ["NEO4J_URI"] = UNCONFIGURED_URI
        os.environ["NEO4J_USER"] = "non-configure"
        os.environ["NEO4J_PASSWORD"] = "non-configure"
        return

    problem = safety.isolation_problem(SETTINGS, PRODUCTION_SETTINGS)
    if problem:
        pytest.exit(
            f"REFUS DE DÉMARRER LES TESTS : {problem} Les tests exigent une "
            "base Neo4j de test distincte (TEST_NEO4J_URI).",
            returncode=REFUSAL_CODE,
        )

    # From here on, the application and the scripts only see the test base.
    os.environ["NEO4J_URI"] = SETTINGS["uri"]
    os.environ["NEO4J_USER"] = SETTINGS["user"]
    os.environ["NEO4J_PASSWORD"] = SETTINGS["password"]


def pytest_report_header(config):

    if SETTINGS is None:
        return "TalentMatch : base de test NON configurée (tests Neo4j ignorés)"
    return f"TalentMatch : base de test {SETTINGS['uri']}"


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def read(driver, cypher, **params):

    """Run a read-only query and return a list of dicts."""

    with driver.session(
        default_access_mode=READ_ACCESS, notifications_min_severity="OFF"
    ) as session:
        return session.execute_read(lambda tx: tx.run(cypher, **params).data())


def delete_test_nodes(driver, prefix):

    """Delete only Candidat/Offre nodes whose identifier starts with prefix."""

    if not prefix.startswith(TEST_PREFIX):
        raise ValueError(f"préfixe de nettoyage refusé : {prefix!r}")

    with driver.session(notifications_min_severity="OFF") as session:
        session.execute_write(lambda tx: tx.run("""
            MATCH (n)
            WHERE (n:Candidat AND n.idCandidat STARTS WITH $prefix)
               OR (n:Offre AND n.idOffre STARTS WITH $prefix)
            DETACH DELETE n
        """, prefix=prefix).consume())


# ------------------------------------------------------------------
# Fixtures
# ------------------------------------------------------------------

@pytest.fixture(scope="session")
def test_settings():

    if SETTINGS is None:
        pytest.skip(
            "base Neo4j de test non configurée : définir TEST_NEO4J_URI, "
            "TEST_NEO4J_USER et TEST_NEO4J_PASSWORD (voir .env.test.example)"
        )
    return SETTINGS


@pytest.fixture(scope="session")
def driver(test_settings):

    graph_driver = GraphDatabase.driver(
        test_settings["uri"],
        auth=(test_settings["user"], test_settings["password"]),
    )
    graph_driver.verify_connectivity()
    yield graph_driver
    graph_driver.close()


@pytest.fixture(scope="session")
def export():

    from rebuild_graph import load_export

    data, _ = load_export(EXPORT_FILE)
    return data


@pytest.fixture(scope="session")
def run_rebuild(test_settings):

    def run(*args):
        command = [
            sys.executable, str(PROJECT_ROOT / "scripts" / "rebuild_graph.py"),
            "--cible", test_settings["uri"], *args,
        ]
        return subprocess.run(
            command, cwd=PROJECT_ROOT, env=dict(os.environ),
            capture_output=True, text=True, timeout=600,
        )

    return run


@pytest.fixture(scope="session")
def prepared_graph(driver, export, run_rebuild):

    """Test base rebuilt from the export (or verified identical)."""

    from graph_model import counts, read_graph
    from rebuild_graph import compare

    # Leftovers of an interrupted previous run (test identifiers only).
    delete_test_nodes(driver, TEST_PREFIX)

    with driver.session(
        default_access_mode=READ_ACCESS, notifications_min_severity="OFF"
    ) as session:
        try:
            database = session.execute_read(read_graph)
        except ValueError as error:
            pytest.exit(f"REFUS : base de test inattendue : {error}", REFUSAL_CODE)

    missing, different, extra = compare(database, export)
    if different or extra:
        pytest.exit(
            "REFUS : la base de test contient des données qui ne viennent pas "
            f"de l'export ({len(different)} différentes, {len(extra)} en trop). "
            "Utilisez une base de test vide.",
            REFUSAL_CODE,
        )

    if not any(counts(database)["noeuds"].values()):
        initial_state, args = "vide", ()
    elif missing:
        initial_state, args = "partielle", ("--reprendre",)
    else:
        initial_state, args = "identique", ()

    result = run_rebuild(*args)
    assert result.returncode == 0, result.stdout + result.stderr
    return {"etat_initial": initial_state, "sortie": result.stdout}


@pytest.fixture(scope="session")
def api(prepared_graph, test_settings):

    import app.main as main
    from fastapi.testclient import TestClient

    # Hard guard: the application driver must reach the test server.
    expected = safety.server_id(
        test_settings["uri"], test_settings["user"], test_settings["password"]
    )
    with main.driver.session(database="system") as session:
        actual = session.run(
            "SHOW DATABASES YIELD name, serverID "
            "WHERE name = 'neo4j' RETURN serverID"
        ).single()["serverID"]
    if actual != expected:
        pytest.exit("REFUS : l'API n'est pas connectée à la base de test.", REFUSAL_CODE)

    with TestClient(main.app) as client:
        yield client


@pytest.fixture
def new_id(driver):

    """Factory of unique temporary identifiers; cleans them up afterwards."""

    prefix = f"{RUN_PREFIX}{secrets.token_hex(2).upper()}_"
    counter = iter(range(1, 1000))

    def make(kind):
        return f"{prefix}{kind}{next(counter)}"

    yield make
    delete_test_nodes(driver, prefix)
