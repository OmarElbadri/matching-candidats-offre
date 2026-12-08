"""CRUD candidats et relations POSSEDE et EXERCE (via l'API)."""

import pytest

from tests.conftest import read


@pytest.fixture(scope="module")
def references(api):

    competences = api.get("/competences").json()
    metiers = api.get("/metiers").json()
    return {"competences": competences, "metiers": metiers}


def candidate_payload(identifier, competences, metiers=None, **overrides):

    payload = {
        "idCandidat": identifier,
        "nom": "Test",
        "prenom": "Automatique",
        "email": "test@example.invalid",
        "ville": "Paris",
        "anneesExperience": 3,
        "niveauEtude": "Master",
        "competences": competences,
    }
    if metiers is not None:
        payload["metiers"] = metiers
    payload.update(overrides)
    return payload


def find_candidate(api, identifier):

    data = api.get("/candidats").json()
    matches = [c for c in data["candidats"] if c["idCandidat"] == identifier]
    return matches[0] if matches else None


def possede(driver, identifier):

    return {
        row["nom"]: row["niveau"]
        for row in read(driver, """
            MATCH (:Candidat {idCandidat: $id})-[r:POSSEDE]->(c:Competence)
            RETURN c.nom AS nom, r.niveau AS niveau
        """, id=identifier)
    }


def exerce(driver, identifier):

    return {
        row["idMetier"]: row["score"]
        for row in read(driver, """
            MATCH (:Candidat {idCandidat: $id})-[r:EXERCE]->(m:Metier)
            RETURN m.idMetier AS idMetier, r.score AS score
        """, id=identifier)
    }


def test_create_read_update_delete_candidate(api, driver, references, new_id):

    identifier = new_id("CAND")
    skills = references["competences"]
    jobs = references["metiers"]

    created = api.post("/candidats", json=candidate_payload(
        identifier,
        [{"nom": skills[3], "niveau": "Avancé"},
         {"nom": skills[0], "niveau": "Débutant"}],
        [{"idMetier": jobs[1]["idMetier"], "score": 2},
         {"idMetier": jobs[0]["idMetier"]}],
    ))
    assert created.status_code == 201, created.text

    # POSSEDE with levels, EXERCE with integer score (or no score).
    assert possede(driver, identifier) == {skills[3]: "Avancé", skills[0]: "Débutant"}
    assert exerce(driver, identifier) == {
        jobs[1]["idMetier"]: 2, jobs[0]["idMetier"]: None
    }
    assert isinstance(exerce(driver, identifier)[jobs[1]["idMetier"]], int)

    listed = find_candidate(api, identifier)
    assert listed["nom"] == "Test" and listed["anneesExperience"] == 3
    # Lists are returned in a stable order (skills and professions by name).
    assert [c["nom"] for c in listed["competences"]] == sorted([skills[3], skills[0]])
    assert [m["nom"] for m in listed["metiers"]] == sorted([jobs[1]["nom"], jobs[0]["nom"]])

    updated = api.put(f"/candidats/{identifier}", json=candidate_payload(
        identifier, [{"nom": skills[5], "niveau": "Intermédiaire"}],
        ville="Lyon",
    ))
    assert updated.status_code == 200, updated.text
    listed = find_candidate(api, identifier)
    assert listed["ville"] == "Lyon"
    # POSSEDE replaced; EXERCE untouched because "metiers" was not sent.
    assert possede(driver, identifier) == {skills[5]: "Intermédiaire"}
    assert exerce(driver, identifier) == {
        jobs[1]["idMetier"]: 2, jobs[0]["idMetier"]: None
    }

    deleted = api.delete(f"/candidats/{identifier}")
    assert deleted.status_code == 200
    assert find_candidate(api, identifier) is None
    assert api.delete(f"/candidats/{identifier}").status_code == 404


def test_exerce_differential_update(api, driver, references, new_id):

    identifier = new_id("CAND")
    jobs = [job["idMetier"] for job in references["metiers"]]

    api.post("/candidats", json=candidate_payload(
        identifier, [],
        [{"idMetier": jobs[0], "score": 3}, {"idMetier": jobs[1], "score": 1}],
    )).raise_for_status()

    # Keep jobs[0] without a score (score preserved), drop jobs[1], add jobs[2].
    api.put(f"/candidats/{identifier}", json=candidate_payload(
        identifier, [], [{"idMetier": jobs[0]}, {"idMetier": jobs[2], "score": 4}],
    )).raise_for_status()
    assert exerce(driver, identifier) == {jobs[0]: 3, jobs[2]: 4}

    # Empty list = remove every EXERCE of this candidate only.
    api.put(f"/candidats/{identifier}", json=candidate_payload(
        identifier, [], [],
    )).raise_for_status()
    assert exerce(driver, identifier) == {}
    assert find_candidate(api, identifier)["metiers"] == []


def test_candidate_without_profession_is_listed(api, references, new_id):

    identifier = new_id("CAND")
    api.post("/candidats", json=candidate_payload(
        identifier, [{"nom": references["competences"][0], "niveau": "Avancé"}]
    )).raise_for_status()
    assert find_candidate(api, identifier)["metiers"] == []


def test_candidate_errors(api, references, new_id):

    identifier = new_id("CAND")
    skills = references["competences"]
    job = references["metiers"][0]["idMetier"]
    payload = candidate_payload(identifier, [{"nom": skills[0], "niveau": "Avancé"}])

    assert api.post("/candidats", json=payload).status_code == 201
    assert api.post("/candidats", json=payload).status_code == 409

    unknown_skill = candidate_payload(
        new_id("CAND"), [{"nom": "Compétence inexistante ZZ", "niveau": "Avancé"}]
    )
    assert api.post("/candidats", json=unknown_skill).status_code == 404

    unknown_job = candidate_payload(new_id("CAND"), [], [{"idMetier": "ZZ_INCONNU"}])
    assert api.post("/candidats", json=unknown_job).status_code == 404

    duplicate_job = candidate_payload(
        new_id("CAND"), [], [{"idMetier": job}, {"idMetier": job}]
    )
    assert api.post("/candidats", json=duplicate_job).status_code == 400

    bad_level = candidate_payload(new_id("CAND"), [{"nom": skills[0], "niveau": "Expert"}])
    assert api.post("/candidats", json=bad_level).status_code == 422

    # Identifier in the URL different from the body.
    assert api.put(f"/candidats/{identifier}", json=candidate_payload(
        new_id("CAND"), []
    )).status_code == 400
    # Unknown candidate.
    missing = new_id("CAND")
    assert api.put(f"/candidats/{missing}", json=candidate_payload(
        missing, []
    )).status_code == 404


def test_existing_candidates_are_unchanged(api, export):

    """The 100 exported candidates are returned with their exact data."""

    listed = {c["idCandidat"]: c for c in api.get("/candidats").json()["candidats"]}
    for node in export["noeuds"]["Candidat"]:
        candidate = listed[node["idCandidat"]]
        for key in ("nom", "prenom", "email", "ville", "anneesExperience", "niveauEtude"):
            assert candidate[key] == node.get(key)

    expected_jobs = {}
    for rel in export["relations"]["EXERCE"]:
        expected_jobs.setdefault(rel["de"], {})[rel["vers"]] = rel["proprietes"].get("score")
    for node in export["noeuds"]["Candidat"]:
        jobs = listed[node["idCandidat"]]["metiers"]
        assert {m["idMetier"]: m["score"] for m in jobs} == expected_jobs.get(node["idCandidat"], {})
    # CAND100 has no profession and is still listed.
    assert listed["CAND100"]["metiers"] == []
