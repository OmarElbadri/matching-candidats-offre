"""Reconstruction depuis data/graph_export.json, idempotence et contraintes."""

import json

import pytest
from neo4j import READ_ACCESS
from neo4j.exceptions import ConstraintError

from graph_model import UNIQUENESS_CONSTRAINTS, counts, fingerprint, read_graph
from rebuild_graph import check_constraints, compare
from tests.conftest import EXPORT_FILE, read


EXPECTED_COUNTS = {
    "noeuds": {"Competence": 50, "Metier": 10, "Candidat": 100, "Offre": 30},
    "relations": {"POSSEDE": 630, "REQUIERT": 142, "EXERCE": 219, "CONCERNE": 30},
}


def current_graph(driver):

    with driver.session(
        default_access_mode=READ_ACCESS, notifications_min_severity="OFF"
    ) as session:
        return session.execute_read(read_graph)


def test_export_file_is_consistent(export):

    meta = json.loads(EXPORT_FILE.read_text(encoding="utf-8"))["meta"]
    assert counts(export) == EXPECTED_COUNTS
    assert fingerprint(export) == meta["empreinte_sha256"]


def test_rebuild_reproduces_the_export(prepared_graph, driver, export):

    if prepared_graph["etat_initial"] == "identique":
        assert "aucune écriture" in prepared_graph["sortie"]
    else:
        assert "SUCCÈS" in prepared_graph["sortie"]
    database = current_graph(driver)
    assert compare(database, export) == ([], [], [])
    assert fingerprint(database) == fingerprint(export)


def test_rebuild_is_idempotent(prepared_graph, driver, export, run_rebuild):

    before = current_graph(driver)
    result = run_rebuild()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "aucune écriture nécessaire" in result.stdout
    after = current_graph(driver)
    assert after == before
    assert counts(after) == EXPECTED_COUNTS


def test_verify_mode_reports_identical(prepared_graph, run_rebuild):

    result = run_rebuild("--verifier")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "IDENTIQUE" in result.stdout
    assert "absentes" not in result.stdout


def test_rebuild_refuses_foreign_data(prepared_graph, driver, new_id, run_rebuild, export):

    candidate = new_id("CAND")
    with driver.session() as session:
        session.run(
            "CREATE (:Candidat {idCandidat: $id, nom: 'Test'})", id=candidate
        ).consume()

    for args in ((), ("--reprendre",)):
        result = run_rebuild(*args)
        assert result.returncode != 0
        assert "ARRÊT (aucune écriture effectuée)" in result.stderr

    # Nothing was written or removed by the refused runs.
    _, _, extra = compare(current_graph(driver), export)
    assert extra == [("Candidat", candidate)]


def test_rebuild_refuses_a_modified_export(prepared_graph, tmp_path, run_rebuild):

    altered = json.loads(EXPORT_FILE.read_text(encoding="utf-8"))
    altered["relations"]["EXERCE"][0]["proprietes"]["score"] += 1
    path = tmp_path / "export_modifie.json"
    path.write_text(json.dumps(altered, ensure_ascii=False), encoding="utf-8")

    result = run_rebuild("--fichier", str(path))
    assert result.returncode != 0
    assert "empreinte SHA-256 ne correspond pas" in result.stderr


def test_rebuild_refuses_a_target_other_than_neo4j_uri(prepared_graph, run_rebuild):

    # argparse keeps the last --cible: this one differs from NEO4J_URI.
    result = run_rebuild("--cible", "bolt://autre-base.invalid:7687")
    assert result.returncode != 0
    assert "ne correspond pas à NEO4J_URI" in result.stderr


def test_all_uniqueness_constraints_exist(prepared_graph, driver):

    with driver.session(default_access_mode=READ_ACCESS) as session:
        assert check_constraints(session) == []
    names = {row["name"] for row in read(driver, "SHOW CONSTRAINTS YIELD name")}
    assert {name for name, _, _ in UNIQUENESS_CONSTRAINTS} <= names


@pytest.mark.parametrize("label, prop", [
    ("Competence", "idCompetence"),
    ("Competence", "nom"),
    ("Candidat", "idCandidat"),
    ("Offre", "idOffre"),
    ("Metier", "idMetier"),
])
def test_constraints_reject_duplicates(prepared_graph, driver, label, prop):

    value = read(driver, f"MATCH (n:`{label}`) RETURN n.`{prop}` AS v LIMIT 1")[0]["v"]
    before = read(driver, f"MATCH (n:`{label}`) RETURN count(n) AS c")[0]["c"]

    with pytest.raises(ConstraintError):
        with driver.session() as session:
            session.execute_write(lambda tx: tx.run(
                f"CREATE (n:`{label}`) SET n.`{prop}` = $value", value=value
            ).consume())

    after = read(driver, f"MATCH (n:`{label}`) RETURN count(n) AS c")[0]["c"]
    assert after == before
