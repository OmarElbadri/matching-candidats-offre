"""Matching : scores, classement et informations affichées.

Les scores attendus sont recalculés ici, indépendamment de l'API, à partir
de data/graph_export.json et de la table de satisfaction documentée. Le
classement est aussi comparé au classement validé enregistré dans
tests/data/matching_reference.json.
"""

import json
from pathlib import Path

import pytest


REFERENCE = json.loads(
    (Path(__file__).parent / "data" / "matching_reference.json").read_text(encoding="utf-8")
)["offres"]

LEVELS = {"Débutant": 1, "Intermédiaire": 2, "Avancé": 3}
# (niveau du candidat, niveau requis) -> satisfaction, when below the requirement.
PARTIAL = {(1, 2): 0.5, (2, 3): 0.5, (1, 3): 0.25}


def satisfaction(candidate_level, required_level):

    if candidate_level is None:
        return 0
    have, need = LEVELS[candidate_level], LEVELS[required_level]
    return 1.0 if have >= need else PARTIAL.get((have, need), 0)


@pytest.fixture(scope="module")
def model(export):

    names = {n["idCompetence"]: n["nom"] for n in export["noeuds"]["Competence"]}
    owned, required, jobs = {}, {}, {}
    for rel in export["relations"]["POSSEDE"]:
        owned.setdefault(rel["de"], {})[names[rel["vers"]]] = rel["proprietes"]["niveau"]
    for rel in export["relations"]["REQUIERT"]:
        required.setdefault(rel["de"], {})[names[rel["vers"]]] = rel["proprietes"]["niveauRequis"]
    for rel in export["relations"]["EXERCE"]:
        jobs.setdefault(rel["de"], {})[rel["vers"]] = rel["proprietes"].get("score")
    return {
        "owned": owned, "required": required, "jobs": jobs,
        "candidates": [n["idCandidat"] for n in export["noeuds"]["Candidat"]],
        "offers": [n["idOffre"] for n in export["noeuds"]["Offre"]],
        "offer_job": {r["de"]: r["vers"] for r in export["relations"]["CONCERNE"]},
    }


def expected_score(model, offer, candidate):

    required = model["required"][offer]
    owned = model["owned"].get(candidate, {})
    total = sum(satisfaction(owned.get(skill), level) for skill, level in required.items())
    return round(total / len(required) * 100, 2)


def test_reference_covers_the_30_offers(model):

    assert sorted(REFERENCE) == sorted(model["offers"]) and len(REFERENCE) == 30


@pytest.mark.parametrize("offer", sorted(REFERENCE))
def test_matching_scores_and_ranking(api, model, offer):

    data = api.get(f"/matching/{offer}").json()
    candidates = data["candidats"]

    # Every candidate is present exactly once (with or without profession).
    assert sorted(c["id"] for c in candidates) == sorted(model["candidates"])

    # Scores: independent recomputation.
    for candidate in candidates:
        assert candidate["score"] == expected_score(model, offer, candidate["id"])

    # Ranking: identical to the validated reference, score descending and
    # equal scores ordered by candidate id.
    assert [[c["id"], c["score"]] for c in candidates] == REFERENCE[offer]
    keys = [(-c["score"], c["id"]) for c in candidates]
    assert keys == sorted(keys)

    # Offer profession (CONCERNE) and required skills in a stable order.
    assert data["offre"]["idMetier"] == model["offer_job"][offer]
    names = [s["nom"] for s in data["offre"]["competencesRequises"]]
    assert names == sorted(names)
    assert {s["nom"]: s["niveauRequis"] for s in data["offre"]["competencesRequises"]} == (
        model["required"][offer]
    )

    # Professions exercised by the candidates (EXERCE), distinct from the
    # offer profession, and the details of each candidate.
    for candidate in candidates:
        assert {m["idMetier"]: m["score"] for m in candidate["metiers"]} == (
            model["jobs"].get(candidate["id"], {})
        )
        assert [d["competence"] for d in candidate["details"]] == names


def test_candidates_with_several_or_no_professions(api, model):

    data = api.get(f"/matching/{sorted(REFERENCE)[0]}").json()
    by_id = {c["id"]: c for c in data["candidats"]}
    several = [c for c, jobs in model["jobs"].items() if len(jobs) > 1]
    assert several, "l'export contient des candidats à plusieurs métiers"
    for candidate in several:
        assert len(by_id[candidate]["metiers"]) == len(model["jobs"][candidate])
    assert by_id["CAND100"]["metiers"] == []


def test_matching_of_a_new_offer(api, model, new_id):

    offer = new_id("OFF")
    candidate = new_id("CAND")
    job = sorted(model["offer_job"].values())[0]
    api.post("/offres", json={
        "idOffre": offer, "titre": "Test", "entreprise": "Test", "ville": "Paris",
        "typeContrat": "CDI", "description": "Test", "idMetier": job,
        "competences": [
            {"nom": "Python", "niveauRequis": "Avancé"},
            {"nom": "SQL", "niveauRequis": "Intermédiaire"},
            {"nom": "Docker", "niveauRequis": "Débutant"},
            {"nom": "Java", "niveauRequis": "Avancé"},
        ],
    }).raise_for_status()
    api.post("/candidats", json={
        "idCandidat": candidate, "nom": "Test", "prenom": "Matching",
        "email": "t@example.invalid", "ville": "Paris", "anneesExperience": 2,
        "niveauEtude": "Master",
        "competences": [
            {"nom": "Python", "niveau": "Intermédiaire"},   # 0.5
            {"nom": "SQL", "niveau": "Débutant"},           # 0.5
            {"nom": "Docker", "niveau": "Avancé"},          # 1
        ],                                                  # Java missing: 0
    }).raise_for_status()

    data = api.get(f"/matching/{offer}").json()
    found = [c for c in data["candidats"] if c["id"] == candidate][0]
    assert found["score"] == 50.0
    assert found["competencesSatisfaites"] == ["Docker"]
    assert found["competencesManquantes"] == ["Java"]
    assert found["competencesNiveauInsuffisant"] == ["Python", "SQL"]
    assert found["metiers"] == []
    assert data["offre"]["idMetier"] == job


def test_matching_of_unknown_offer(api):

    assert api.get("/matching/ZZTEST_INCONNUE").status_code == 404
