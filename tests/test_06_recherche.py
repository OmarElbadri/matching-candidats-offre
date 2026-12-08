"""Recherche de candidats par compétences et par métier."""

import pytest


@pytest.fixture(scope="module")
def indexes(export):

    skill_names = {n["idCompetence"]: n["nom"] for n in export["noeuds"]["Competence"]}
    skills_by_candidate = {}
    for rel in export["relations"]["POSSEDE"]:
        skills_by_candidate.setdefault(rel["de"], {})[skill_names[rel["vers"]]] = (
            rel["proprietes"]["niveau"]
        )
    job_names = {n["idMetier"]: n["nom"] for n in export["noeuds"]["Metier"]}
    return {
        "skills_by_candidate": skills_by_candidate,
        "job_names": job_names,
        "exerce": export["relations"]["EXERCE"],
    }


@pytest.mark.parametrize("wanted", [
    ["Python"], ["Python", "SQL"], ["Docker", "Kubernetes"], ["Java", "Python", "SQL"],
])
def test_search_by_skills_matches_the_export(api, indexes, wanted):

    response = api.get("/candidats/recherche", params={"competences": wanted})
    assert response.status_code == 200
    data = response.json()

    expected = sorted(
        candidate for candidate, skills in indexes["skills_by_candidate"].items()
        if all(skill in skills for skill in wanted)
    )
    ids = [c["id"] for c in data["candidats"]]
    assert ids == expected               # same candidates, sorted by id
    assert data["nombreCandidats"] == len(expected)
    for candidate in data["candidats"]:
        found = candidate["competencesTrouvees"]
        assert [s["nom"] for s in found] == sorted(wanted)
        for skill in found:
            assert skill["niveau"] == indexes["skills_by_candidate"][candidate["id"]][skill["nom"]]


def test_search_by_skills_requires_a_skill(api):

    assert api.get("/candidats/recherche").status_code == 422


def test_search_by_skills_finds_a_new_candidate(api, new_id):

    identifier = new_id("CAND")
    api.post("/candidats", json={
        "idCandidat": identifier, "nom": "Test", "prenom": "Recherche",
        "email": "r@example.invalid", "ville": "Lille", "anneesExperience": 1,
        "niveauEtude": "Licence",
        "competences": [{"nom": "Python", "niveau": "Avancé"},
                        {"nom": "SQL", "niveau": "Débutant"}],
    }).raise_for_status()

    data = api.get("/candidats/recherche", params={"competences": ["SQL", "Python"]}).json()
    found = [c for c in data["candidats"] if c["id"] == identifier]
    assert found and found[0]["competencesTrouvees"] == [
        {"nom": "Python", "niveau": "Avancé"}, {"nom": "SQL", "niveau": "Débutant"}
    ]
    assert data["candidats"][-1]["id"] == identifier  # ZZTEST_ sorts last


def test_search_by_profession_matches_exerce(api, indexes):

    for id_metier, name in indexes["job_names"].items():
        data = api.get("/candidats/metier", params={"metier": name}).json()
        expected = {
            rel["de"]: rel["proprietes"].get("score")
            for rel in indexes["exerce"] if rel["vers"] == id_metier
        }
        ids = [c["id"] for c in data["candidats"]]
        assert ids == sorted(expected)
        assert {c["id"]: c["score"] for c in data["candidats"]} == expected
        assert all(c["idMetier"] == id_metier and c["metier"] == name for c in data["candidats"])


def test_search_by_profession_finds_a_new_candidate(api, indexes, new_id):

    id_metier, name = sorted(indexes["job_names"].items())[0]
    identifier = new_id("CAND")
    api.post("/candidats", json={
        "idCandidat": identifier, "nom": "Test", "prenom": "Metier",
        "email": "m@example.invalid", "ville": "Lille", "anneesExperience": 1,
        "niveauEtude": "Licence", "competences": [],
        "metiers": [{"idMetier": id_metier, "score": 2}],
    }).raise_for_status()

    data = api.get("/candidats/metier", params={"metier": name}).json()
    assert [c["score"] for c in data["candidats"] if c["id"] == identifier] == [2]


def test_search_by_unknown_profession_is_empty(api):

    data = api.get("/candidats/metier", params={"metier": "Métier inexistant ZZ"}).json()
    assert data["nombreCandidats"] == 0 and data["candidats"] == []
