"""Connexion Neo4j : base de test joignable et distincte de la production."""

from tests import safety
from tests.conftest import PRODUCTION_SETTINGS, read


def test_test_database_is_reachable(driver):

    assert read(driver, "RETURN 1 AS ok") == [{"ok": 1}]


def test_test_server_is_not_the_production_server(test_settings):

    test_id = safety.server_id(
        test_settings["uri"], test_settings["user"], test_settings["password"]
    )
    assert test_id is not None
    for production in PRODUCTION_SETTINGS:
        if production["user"] and production["password"]:
            # None when the production is not reachable: still distinct.
            assert safety.server_id(
                production["uri"], production["user"], production["password"]
            ) != test_id


def test_api_root_answers(api):

    response = api.get("/")
    assert response.status_code == 200


def test_production_configuration_was_captured_before_redirection(test_settings):

    # The guard compared the test base with the real production settings,
    # not with the redirected NEO4J_URI.
    assert PRODUCTION_SETTINGS, "aucune configuration de production trouvée"
    assert all(p["uri"] != test_settings["uri"] for p in PRODUCTION_SETTINGS)
