"""Dernier test : la base de test est revenue exactement à l'export.

Prouve que chaque test a nettoyé les données qu'il avait créées, et
seulement celles-là (aucun nœud ni aucune relation de l'export supprimé ou
modifié).
"""


def test_test_database_is_back_to_the_export(prepared_graph, run_rebuild):

    result = run_rebuild("--verifier")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "IDENTIQUE" in result.stdout
