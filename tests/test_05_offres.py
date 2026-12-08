"""CRUD offres et relations REQUIERT et CONCERNE (via l'API)."""

import pytest

from tests.conftest import read


@pytest.fixture(scope="module")
def references(api):

    return {
        "competences": api.get("/competences").json(),
        "metiers": api.get("/metiers").json(),
    }


def offer_payload(identifier, id_metier, competences, **overrides):

    payload = {
        "idOffre": identifier,
        "titre": "Offre de test",
        "entreprise": "Entreprise de test",
        "ville": "Nantes",
        "typeContrat": "CDI",
        "description": "Première ligne.\nSeconde ligne.",
        "idMetier": id_metier,
        "competences": competences,
    }
    payload.update(overrides)
    return payload


def find_offer(api, identifier):

    matches = [o for o in api.get("/offres").json() if o["id"] == identifier]
    return matches[0] if matches else None


def requiert(driver, identifier):

    return {
        row["nom"]: row["niveau"]
        for row in read(driver, """
            MATCH (:Offre {idOffre: $id})-[r:REQUIERT]->(c:Competence)
            RETURN c.nom AS nom, r.niveauRequis AS niveau
        """, id=identifier)
    }


def concerne(driver, identifier):

    return [
        row["idMetier"]
        for row in read(driver, """
            MATCH (:Offre {idOffre: $id})-[:CONCERNE]->(m:Metier)
            RETURN m.idMetier AS idMetier
        """, id=identifier)
    ]


def test_create_read_update_delete_offer(api, driver, references, new_id):

    identifier = new_id("OFF")
    skills = references["competences"]
    jobs = references["metiers"]

    created = api.post("/offres", json=offer_payload(
        identifier, jobs[0]["idMetier"],
        [{"nom": skills[7], "niveauRequis": "Avancé"},
         {"nom": skills[2], "niveauRequis": "Débutant"}],
    ))
    assert created.status_code == 201, created.text
    assert requiert(driver, identifier) == {skills[7]: "Avancé", skills[2]: "Débutant"}
    assert concerne(driver, identifier) == [jobs[0]["idMetier"]]

    listed = find_offer(api, identifier)
    assert listed["metier"] == jobs[0]["nom"]
    assert listed["idMetier"] == jobs[0]["idMetier"]
    assert listed["description"] == "Première ligne.\nSeconde ligne."
    assert [c["nom"] for c in listed["competences"]] == sorted([skills[7], skills[2]])

    updated = api.put(f"/offres/{identifier}", json=offer_payload(
        identifier, jobs[1]["idMetier"],
        [{"nom": skills[4], "niveauRequis": "Intermédiaire"}],
        titre="Offre modifiée",
    ))
    assert updated.status_code == 200, updated.text
    # Exactly one CONCERNE (replaced) and REQUIERT replaced.
    assert concerne(driver, identifier) == [jobs[1]["idMetier"]]
    assert requiert(driver, identifier) == {skills[4]: "Intermédiaire"}
    assert find_offer(api, identifier)["titre"] == "Offre modifiée"

    assert api.delete(f"/offres/{identifier}").status_code == 200
    assert find_offer(api, identifier) is None
    assert api.delete(f"/offres/{identifier}").status_code == 404


def test_offer_errors(api, references, new_id):

    skills = references["competences"]
    job = references["metiers"][0]["idMetier"]
    identifier = new_id("OFF")
    payload = offer_payload(identifier, job, [{"nom": skills[0], "niveauRequis": "Avancé"}])

    assert api.post("/offres", json=payload).status_code == 201
    assert api.post("/offres", json=payload).status_code == 409

    assert api.post("/offres", json=offer_payload(
        new_id("OFF"), "ZZ_INCONNU", []
    )).status_code == 404
    assert api.post("/offres", json=offer_payload(
        new_id("OFF"), job, [{"nom": "Compétence inexistante ZZ", "niveauRequis": "Avancé"}]
    )).status_code == 404
    missing = new_id("OFF")
    assert api.put(f"/offres/{missing}", json=offer_payload(missing, job, [])).status_code == 404
    assert api.put(f"/offres/{identifier}", json=offer_payload(
        new_id("OFF"), job, []
    )).status_code == 400


def test_existing_offers_are_unchanged(api, export):

    listed = {o["id"]: o for o in api.get("/offres").json()}
    assert sorted(listed) == sorted(n["idOffre"] for n in export["noeuds"]["Offre"])

    metiers = {n["idMetier"]: n["nom"] for n in export["noeuds"]["Metier"]}
    concerne_map = {r["de"]: r["vers"] for r in export["relations"]["CONCERNE"]}
    requiert_map = {}
    for rel in export["relations"]["REQUIERT"]:
        requiert_map.setdefault(rel["de"], {})[rel["vers"]] = rel["proprietes"]["niveauRequis"]
    skill_names = {n["idCompetence"]: n["nom"] for n in export["noeuds"]["Competence"]}

    for node in export["noeuds"]["Offre"]:
        offer = listed[node["idOffre"]]
        for key in ("titre", "entreprise", "ville", "typeContrat", "description"):
            assert offer[key] == node.get(key)
        assert offer["idMetier"] == concerne_map[node["idOffre"]]
        assert offer["metier"] == metiers[concerne_map[node["idOffre"]]]
        expected = {
            skill_names[k]: v for k, v in requiert_map.get(node["idOffre"], {}).items()
        }
        assert {c["nom"]: c["niveauRequis"] for c in offer["competences"]} == expected
        names = [c["nom"] for c in offer["competences"]]
        assert names == sorted(names)
