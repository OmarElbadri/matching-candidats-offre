"""Garde-fous de la suite de tests : la base de test doit être isolée.

La configuration de test est distincte de celle de l'application :

    TEST_NEO4J_URI, TEST_NEO4J_USER, TEST_NEO4J_PASSWORD

lues dans l'environnement ou, à défaut, dans le fichier .env.test (ignoré
par Git, voir .env.test.example).

Les tests refusent de démarrer si la base de test est la base de
production, c'est-à-dire si :
  * l'URI de test désigne le même hôte et le même port que NEO4J_URI
    (variable d'environnement ou fichier .env) ;
  * ou, quand la production est joignable, si les deux URI mènent au même
    serveur Neo4j (même serverID, lu en lecture seule).
"""

import ipaddress
import os
import socket
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
TEST_ENV_FILE = PROJECT_ROOT / ".env.test"

TEST_VARIABLES = ("TEST_NEO4J_URI", "TEST_NEO4J_USER", "TEST_NEO4J_PASSWORD")
DEFAULT_BOLT_PORT = 7687


def load_test_settings():

    """Return {"uri", "user", "password"} for the test database, or None."""

    file_values = dotenv_values(TEST_ENV_FILE) if TEST_ENV_FILE.exists() else {}
    values = {
        name: (os.environ.get(name) or file_values.get(name) or "")
        for name in TEST_VARIABLES
    }
    if not all(values[name].strip() for name in TEST_VARIABLES):
        return None
    return {
        "uri": values["TEST_NEO4J_URI"].strip(),
        "user": values["TEST_NEO4J_USER"].strip(),
        "password": values["TEST_NEO4J_PASSWORD"],
    }


def load_production_settings():

    """Every production configuration that can be found (env and .env)."""

    found = []
    file_values = dotenv_values(ENV_FILE) if ENV_FILE.exists() else {}
    for source in (os.environ, file_values):
        uri = (source.get("NEO4J_URI") or "").strip()
        if uri:
            found.append({
                "uri": uri,
                "user": (source.get("NEO4J_USER") or "").strip(),
                "password": source.get("NEO4J_PASSWORD") or "",
            })
    return found


def _endpoint(uri):

    parts = urlsplit(uri if "://" in uri else f"bolt://{uri}")
    host = (parts.hostname or "localhost").lower()
    return host, parts.port or DEFAULT_BOLT_PORT


def _addresses(host):

    try:
        if host == "localhost" or ipaddress.ip_address(host).is_loopback:
            return {"loopback"}
    except ValueError:
        pass
    try:
        resolved = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return {host}
    return {
        "loopback" if ipaddress.ip_address(ip.split("%")[0]).is_loopback else ip
        for ip in resolved
    } | {host}


def same_endpoint(uri_a, uri_b):

    """True if both URIs point to the same host (resolved) and port."""

    host_a, port_a = _endpoint(uri_a)
    host_b, port_b = _endpoint(uri_b)
    return port_a == port_b and bool(_addresses(host_a) & _addresses(host_b))


def server_id(uri, user, password):

    """serverID of the Neo4j instance behind uri (read-only), or None."""

    from neo4j import READ_ACCESS, GraphDatabase

    try:
        with GraphDatabase.driver(uri, auth=(user, password)) as driver:
            with driver.session(
                database="system", default_access_mode=READ_ACCESS
            ) as session:
                record = session.run(
                    "SHOW DATABASES YIELD name, serverID "
                    "WHERE name = 'neo4j' RETURN serverID"
                ).single()
                return record["serverID"] if record else None
    except Exception:
        return None


def isolation_problem(test_settings, productions):

    """Return a reason to refuse the test run, or None if isolated.

    productions: result of load_production_settings(), read BEFORE the
    test configuration is copied into NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD.
    """

    for production in productions:
        if same_endpoint(test_settings["uri"], production["uri"]):
            return (
                f"l'URI de test ({test_settings['uri']}) désigne la même base "
                f"que l'URI de production ({production['uri']})."
            )

    test_id = server_id(
        test_settings["uri"], test_settings["user"], test_settings["password"]
    )
    for production in productions:
        if not (production["user"] and production["password"]):
            continue
        production_id = server_id(
            production["uri"], production["user"], production["password"]
        )
        if test_id is not None and test_id == production_id:
            return (
                "l'URI de test et l'URI de production mènent au même serveur "
                f"Neo4j (serverID {test_id})."
            )
    return None
