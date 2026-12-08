from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import create_neo4j_driver


# ==========================================
# NEO4J CONNECTION
# ==========================================

# Credentials come from NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD (.env).
# A missing variable raises an explicit ConfigurationError at startup.
driver = create_neo4j_driver()


# ==========================================
# PYDANTIC MODELS
# ==========================================

class CompetenceCandidat(BaseModel):
    nom: str
    niveau: Literal["Débutant", "Intermédiaire", "Avancé"]


class MetierCandidat(BaseModel):
    idMetier: str
    # Property "score" of the (Candidat)-[:EXERCE]->(Metier) relationship.
    # Distinct from the offer matching score. None = no value provided.
    # int first: integer scores (the existing convention in Neo4j) are
    # stored as INTEGER, not converted to FLOAT.
    score: int | float | None = Field(default=None, ge=0)


class CandidatModel(BaseModel):
    idCandidat: str
    nom: str
    prenom: str
    email: str
    ville: str
    anneesExperience: int = Field(ge=0)
    niveauEtude: str
    competences: list[CompetenceCandidat] = Field(default_factory=list)
    # None = field not sent: on update, existing EXERCE relationships are kept.
    metiers: list[MetierCandidat] | None = None


class CompetenceOffre(BaseModel):
    nom: str
    niveauRequis: Literal["Débutant", "Intermédiaire", "Avancé"]


class OffreModel(BaseModel):
    idOffre: str
    titre: str
    entreprise: str
    ville: str
    typeContrat: str
    description: str
    idMetier: str
    competences: list[CompetenceOffre]


# ==========================================
# FASTAPI
# ==========================================

app = FastAPI(
    title="Candidate Matching API",
    description="API de correspondance entre candidats et offres d'emploi",
    version="1.0.0"
)


# ==========================================
# LEVELS AND SCORING
# ==========================================

LEVELS = {
    "Débutant": 1,
    "Intermédiaire": 2,
    "Avancé": 3
}


def calculer_satisfaction(niveau_candidat, niveau_requis):

    if niveau_candidat is None:
        return 0

    candidat = LEVELS.get(niveau_candidat, 0)
    requis = LEVELS.get(niveau_requis, 0)

    if candidat >= requis:
        return 1.0

    if requis == 2 and candidat == 1:
        return 0.5

    if requis == 3 and candidat == 2:
        return 0.5

    if requis == 3 and candidat == 1:
        return 0.25

    return 0


# ==========================================
# PROFESSIONS (EXERCE) HELPERS
# ==========================================

def trier_metiers(metiers):

    return sorted(
        (metier for metier in metiers or [] if metier is not None),
        key=lambda metier: ((metier.get("nom") or ""), metier.get("idMetier") or "")
    )


def preparer_metiers(metiers):

    if metiers is None:
        return None

    identifiants = [metier.idMetier for metier in metiers]
    doublons = sorted({
        identifiant for identifiant in identifiants
        if identifiants.count(identifiant) > 1
    })

    if doublons:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Un métier ne peut être associé qu'une seule fois",
                "metiers": doublons
            }
        )

    return [
        {"idMetier": metier.idMetier, "score": metier.score}
        for metier in metiers
    ]


def verifier_metiers_existants(tx, metiers):

    if not metiers:
        return

    identifiants = [metier["idMetier"] for metier in metiers]
    resultat = tx.run("""
        MATCH (m:Metier)
        WHERE m.idMetier IN $identifiants
        RETURN collect(DISTINCT m.idMetier) AS identifiants
    """, identifiants=identifiants).single()

    inconnus = sorted(set(identifiants) - set(resultat["identifiants"]))

    if inconnus:
        raise HTTPException(
            status_code=404,
            detail={
                "message": "Métier introuvable dans Neo4j",
                "metiers": inconnus
            }
        )


def enregistrer_metiers(tx, id_candidat, metiers):

    # Uses existing Metier nodes only (MATCH, never CREATE/MERGE on Metier).
    # Score is only written when a value is provided, so an existing
    # score is never erased by an empty value.
    tx.run("""
        MATCH (c:Candidat {idCandidat: $idCandidat})
        UNWIND $metiers AS metier
        MATCH (m:Metier {idMetier: metier.idMetier})
        MERGE (c)-[r:EXERCE]->(m)
        FOREACH (_ IN CASE WHEN metier.score IS NULL THEN [] ELSE [1] END |
            SET r.score = metier.score
        )
    """, idCandidat=id_candidat, metiers=metiers)


# ==========================================
# ROUTE: HOME
# ==========================================

@app.get("/")
def accueil():

    return {
        "message": "API Candidate Matching opérationnelle",
        "documentation": "/docs"
    }


# ==========================================
# ROUTE: LIST OFFERS
# ==========================================

@app.get("/offres")
def obtenir_offres():

    with driver.session() as session:

        resultat = session.run("""
            MATCH (o:Offre)
            OPTIONAL MATCH (o)-[:CONCERNE]->(m:Metier)
            OPTIONAL MATCH (o)-[r:REQUIERT]->(comp:Competence)
            // Rows sorted before aggregation: collect() keeps row order,
            // so the skills list is returned in a stable order (by name).
            WITH o, m, r, comp
            ORDER BY comp.nom
            RETURN o.idOffre AS id,
                   o.titre AS titre,
                   o.entreprise AS entreprise,
                   o.ville AS ville,
                   o.typeContrat AS typeContrat,
                   o.description AS description,
                   m.idMetier AS idMetier,
                   m.nom AS metier,
                   collect(DISTINCT
                       CASE WHEN comp IS NOT NULL THEN {
                           nom: comp.nom,
                           niveauRequis: r.niveauRequis
                       } END
                   ) AS competences
            ORDER BY o.idOffre
        """)

        offres = [dict(record) for record in resultat]

    return offres


@app.get("/competences")
def obtenir_competences():

    with driver.session() as session:

        resultat = session.run("""
            MATCH (comp:Competence)
            RETURN DISTINCT comp.nom AS nom
            ORDER BY comp.nom
        """)

        return [record["nom"] for record in resultat]


@app.get("/metiers")
def obtenir_metiers():

    with driver.session() as session:

        resultat = session.run("""
            MATCH (m:Metier)
            RETURN DISTINCT m.idMetier AS idMetier,
                            m.nom AS nom
            ORDER BY nom, idMetier
        """)

        return [dict(record) for record in resultat]


# ==========================================
# ROUTE: MATCHING
# ==========================================

@app.get("/matching/{id_offre}")
def obtenir_matching(id_offre):

    with driver.session() as session:

        # Retrieve the offer
        resultat_offre = session.run("""
            MATCH (o:Offre {idOffre: $idOffre})
            MATCH (o)-[r:REQUIERT]->(comp:Competence)
            // Stable order of the required skills (and so of the details).
            WITH o, r, comp
            ORDER BY comp.nom
            RETURN o.idOffre AS idOffre,
                   o.titre AS titre,
                   o.entreprise AS entreprise,
                   head([(o)-[:CONCERNE]->(m:Metier) | {
                       idMetier: m.idMetier,
                       nom: m.nom
                   }]) AS metierOffre,
                   collect({
                       nom: comp.nom,
                       niveauRequis: r.niveauRequis
                   }) AS competencesRequises
        """, idOffre=id_offre)

        offre = resultat_offre.single()

        if offre is None:
            raise HTTPException(
                status_code=404,
                detail="Offre introuvable"
            )

        competences_requises = offre["competencesRequises"]

        # Profession of the OFFER (CONCERNE), kept distinct from the
        # professions EXERCISED by candidates (EXERCE).
        metier_offre = offre["metierOffre"] or {}

        if not competences_requises:

            return {
                "offre": {
                    "idOffre": offre["idOffre"],
                    "titre": offre["titre"],
                    "entreprise": offre["entreprise"],
                    "idMetier": metier_offre.get("idMetier"),
                    "metier": metier_offre.get("nom"),
                    "competencesRequises": []
                },
                "candidats": []
            }

        # Retrieve candidates.
        # The professions are read with a pattern comprehension: it returns
        # one list per candidate (empty if none), so candidates without a
        # profession are kept and several EXERCE relationships never
        # duplicate a candidate nor multiply the collected skills.
        resultat_candidats = session.run("""
            MATCH (c:Candidat)
            OPTIONAL MATCH (c)-[r:POSSEDE]->(comp:Competence)
            RETURN c.idCandidat AS id,
                   c.nom AS nom,
                   c.prenom AS prenom,
                   c.ville AS ville,
                   c.anneesExperience AS experience,
                   c.niveauEtude AS niveauEtude,
                   [(c)-[exerce:EXERCE]->(m:Metier) | {
                       idMetier: m.idMetier,
                       nom: m.nom,
                       score: exerce.score
                   }] AS metiers,
                   collect(DISTINCT
                       CASE WHEN comp IS NOT NULL THEN {
                           nom: comp.nom,
                           niveau: r.niveau
                       } END
                   ) AS competences
            ORDER BY id
        """)

        candidats = []

        for candidat in resultat_candidats:

            competences_candidat = {
                comp["nom"]: comp["niveau"]
                for comp in candidat["competences"]
                if comp is not None
            }

            score_total = 0

            satisfaites = []
            manquantes = []
            insuffisantes = []
            details = []

            for competence_requise in competences_requises:

                nom_competence = competence_requise["nom"]
                niveau_requis = competence_requise["niveauRequis"]

                niveau_candidat = competences_candidat.get(
                    nom_competence
                )

                satisfaction = calculer_satisfaction(
                    niveau_candidat,
                    niveau_requis
                )

                score_total += satisfaction

                details.append({
                    "competence": nom_competence,
                    "niveauRequis": niveau_requis,
                    "niveauCandidat": niveau_candidat,
                    "satisfaction": satisfaction * 100
                })

                if niveau_candidat is None:

                    manquantes.append(nom_competence)

                elif satisfaction == 1:

                    satisfaites.append(nom_competence)

                else:

                    insuffisantes.append(nom_competence)

            score = (
                score_total
                / len(competences_requises)
                * 100
            )

            candidats.append({
                "id": candidat["id"],
                "nom": candidat["nom"],
                "prenom": candidat["prenom"],
                "ville": candidat["ville"],
                "experience": candidat["experience"],
                "niveauEtude": candidat["niveauEtude"],
                # Professions exercised by the candidate (EXERCE.score is
                # NOT the matching score below).
                "metiers": trier_metiers(candidat["metiers"]),
                "score": round(score, 2),
                "competencesSatisfaites": satisfaites,
                "competencesManquantes": manquantes,
                "competencesNiveauInsuffisant": insuffisantes,
                "details": details
            })

        # Ranking: score descending (unchanged); equal scores are now
        # ordered by candidate id so that the ranking is deterministic.
        candidats.sort(
            key=lambda candidat: (-candidat["score"], candidat["id"])
        )

    return {
        "offre": {
            "idOffre": offre["idOffre"],
            "titre": offre["titre"],
            "entreprise": offre["entreprise"],
            "idMetier": metier_offre.get("idMetier"),
            "metier": metier_offre.get("nom"),
            "competencesRequises": competences_requises
        },
        "candidats": candidats
    }

# ==========================================
# ROUTE: SEARCH CANDIDATES BY MULTIPLE SKILLS
# ==========================================

@app.get("/candidats/recherche")
def rechercher_candidats(competences: list[str] = Query(...)):

    if not competences:
        raise HTTPException(
            status_code=400,
            detail="Au moins une compétence est requise"
        )

    competences = list(dict.fromkeys(competences))

    with driver.session() as session:

        resultat = session.run("""
            MATCH (c:Candidat)-[r:POSSEDE]->(comp:Competence)
            WHERE comp.nom IN $competences

            // Stable order of the found skills (by name).
            WITH c, r, comp
            ORDER BY comp.nom

            WITH c,
                 collect(DISTINCT comp.nom) AS competencesNoms,
                 collect(DISTINCT {
                nom: comp.nom,
                niveau: r.niveau
            }) AS competencesTrouvees

            WHERE size(competencesNoms) = size($competences)

            RETURN c.idCandidat AS id,
                   c.nom AS nom,
                   c.prenom AS prenom,
                   c.ville AS ville,
                   c.anneesExperience AS experience,
                   c.niveauEtude AS niveauEtude,
                   competencesTrouvees

            ORDER BY c.idCandidat
        """, competences=competences)

        candidats = [dict(record) for record in resultat]

    return {
        "competencesRecherchees": competences,
        "nombreCandidats": len(candidats),
        "candidats": candidats
    }

# ==========================================
# ROUTE: SEARCH CANDIDATES BY PROFESSION
# ==========================================

@app.get("/candidats/metier")
def rechercher_candidats_par_metier(metier: str):

    with driver.session() as session:

        resultat = session.run("""
            MATCH (c:Candidat)-[r:EXERCE]->(m:Metier)
            WHERE m.nom = $metier

            RETURN DISTINCT c.idCandidat AS id,
                   c.nom AS nom,
                   c.prenom AS prenom,
                   c.ville AS ville,
                   c.anneesExperience AS experience,
                   c.niveauEtude AS niveauEtude,
                   m.idMetier AS idMetier,
                   m.nom AS metier,
                   r.score AS score

            ORDER BY id
        """, metier=metier)

        candidats = [dict(record) for record in resultat]

    return {
        "metierRecherche": metier,
        "nombreCandidats": len(candidats),
        "candidats": candidats
    }


# ==========================================
# ROUTES: CANDIDATES CRUD
# ==========================================

@app.post("/candidats", status_code=201)
def creer_candidat(candidat: CandidatModel):

    competences = [
        {"nom": competence.nom, "niveau": competence.niveau}
        for competence in candidat.competences
    ]
    metiers = preparer_metiers(candidat.metiers) or []

    with driver.session() as session:

        def creer_candidat_transaction(tx):

            candidat_existant = tx.run("""
                MATCH (c:Candidat {idCandidat: $idCandidat})
                RETURN c.idCandidat AS idCandidat
                LIMIT 1
            """, idCandidat=candidat.idCandidat).single()

            if candidat_existant is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Un candidat avec cet identifiant existe déjà"
                )

            noms_competences = [competence["nom"] for competence in competences]
            resultat_competences = tx.run("""
                MATCH (comp:Competence)
                WHERE comp.nom IN $nomsCompetences
                RETURN collect(DISTINCT comp.nom) AS noms
            """, nomsCompetences=noms_competences).single()
            competences_existantes = set(resultat_competences["noms"])
            competences_inconnues = sorted(
                set(noms_competences) - competences_existantes
            )

            if competences_inconnues:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "message": "Compétence introuvable dans Neo4j",
                        "competences": competences_inconnues
                    }
                )

            verifier_metiers_existants(tx, metiers)

            proprietes_candidat = candidat.model_dump(
                exclude={"competences", "metiers"}
            )
            tx.run("""
                CREATE (c:Candidat {
                    idCandidat: $idCandidat,
                    nom: $nom,
                    prenom: $prenom,
                    email: $email,
                    ville: $ville,
                    anneesExperience: $anneesExperience,
                    niveauEtude: $niveauEtude
                })
            """, **proprietes_candidat)

            if competences:
                tx.run("""
                    MATCH (c:Candidat {idCandidat: $idCandidat})
                    UNWIND $competences AS competence
                    MATCH (comp:Competence {nom: competence.nom})
                    MERGE (c)-[r:POSSEDE]->(comp)
                    SET r.niveau = competence.niveau
                """,
                idCandidat=candidat.idCandidat,
                competences=competences
                )

            if metiers:
                enregistrer_metiers(tx, candidat.idCandidat, metiers)

        session.execute_write(creer_candidat_transaction)

    return {
        "message": "Candidat créé avec succès",
        "idCandidat": candidat.idCandidat
    }


@app.get("/candidats")
def obtenir_candidats():

    with driver.session() as session:

        resultat = session.run("""
            MATCH (c:Candidat)
            OPTIONAL MATCH (c)-[r:POSSEDE]->(comp:Competence)
            OPTIONAL MATCH (c)-[metier_relation:EXERCE]->(m:Metier)
            // Stable order of the skills list (professions are sorted
            // afterwards by trier_metiers).
            WITH c, r, comp, metier_relation, m
            ORDER BY comp.nom, m.nom
            RETURN c.idCandidat AS idCandidat,
                   c.nom AS nom,
                   c.prenom AS prenom,
                   c.email AS email,
                   c.ville AS ville,
                   c.anneesExperience AS anneesExperience,
                   c.niveauEtude AS niveauEtude,
                   collect(DISTINCT
                       CASE WHEN comp IS NOT NULL THEN {
                           nom: comp.nom,
                           niveau: r.niveau
                       } END
                   ) AS competences,
                   collect(DISTINCT
                       CASE WHEN m IS NOT NULL THEN {
                           idMetier: m.idMetier,
                           nom: m.nom,
                           score: metier_relation.score
                       } END
                   ) AS metiers
            ORDER BY c.idCandidat
        """)

        candidats = []
        for record in resultat:
            candidat = dict(record)
            candidat["metiers"] = trier_metiers(candidat["metiers"])
            candidats.append(candidat)

    return {
        "nombreCandidats": len(candidats),
        "candidats": candidats
    }


@app.put("/candidats/{id_candidat}")
def modifier_candidat(id_candidat: str, candidat: CandidatModel):

    if id_candidat != candidat.idCandidat:
        raise HTTPException(
            status_code=400,
            detail="L'identifiant du candidat ne correspond pas"
        )

    competences = [
        {"nom": competence.nom, "niveau": competence.niveau}
        for competence in candidat.competences
    ]
    # None = professions not sent by the client: EXERCE left untouched.
    metiers = preparer_metiers(candidat.metiers)

    with driver.session() as session:

        def modifier_candidat_transaction(tx):

            candidat_existant = tx.run("""
                MATCH (c:Candidat {idCandidat: $idCandidat})
                RETURN c.idCandidat AS idCandidat
                LIMIT 1
            """, idCandidat=id_candidat).single()

            if candidat_existant is None:
                raise HTTPException(
                    status_code=404,
                    detail="Candidat introuvable"
                )

            noms_competences = [competence["nom"] for competence in competences]
            resultat_competences = tx.run("""
                MATCH (comp:Competence)
                WHERE comp.nom IN $nomsCompetences
                RETURN collect(DISTINCT comp.nom) AS noms
            """, nomsCompetences=noms_competences).single()
            competences_existantes = set(resultat_competences["noms"])
            competences_inconnues = sorted(
                set(noms_competences) - competences_existantes
            )

            if competences_inconnues:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "message": "Compétence introuvable dans Neo4j",
                        "competences": competences_inconnues
                    }
                )

            if metiers is not None:
                verifier_metiers_existants(tx, metiers)

            tx.run("""
                MATCH (c:Candidat {idCandidat: $idCandidat})
                SET c.nom = $nom,
                    c.prenom = $prenom,
                    c.email = $email,
                    c.ville = $ville,
                    c.anneesExperience = $anneesExperience,
                    c.niveauEtude = $niveauEtude
            """,
            idCandidat=id_candidat,
            nom=candidat.nom,
            prenom=candidat.prenom,
            email=candidat.email,
            ville=candidat.ville,
            anneesExperience=candidat.anneesExperience,
            niveauEtude=candidat.niveauEtude
            )

            tx.run("""
                MATCH (c:Candidat {idCandidat: $idCandidat})
                OPTIONAL MATCH (c)-[r:POSSEDE]->()
                DELETE r
            """, idCandidat=id_candidat)

            if competences:
                tx.run("""
                    MATCH (c:Candidat {idCandidat: $idCandidat})
                    UNWIND $competences AS competence
                    MATCH (comp:Competence {nom: competence.nom})
                    MERGE (c)-[r:POSSEDE]->(comp)
                    SET r.niveau = competence.niveau
                """,
                idCandidat=id_candidat,
                competences=competences
                )

            if metiers is not None:
                # Differential sync: only remove EXERCE relationships to
                # professions that are no longer selected; kept ones keep
                # their existing properties (score unchanged unless a new
                # value is provided).
                tx.run("""
                    MATCH (c:Candidat {idCandidat: $idCandidat})
                          -[r:EXERCE]->(m:Metier)
                    WHERE NOT m.idMetier IN $identifiants
                    DELETE r
                """,
                idCandidat=id_candidat,
                identifiants=[metier["idMetier"] for metier in metiers]
                )

                if metiers:
                    enregistrer_metiers(tx, id_candidat, metiers)

        session.execute_write(modifier_candidat_transaction)

    return {
        "message": "Candidat modifié avec succès",
        "idCandidat": id_candidat
    }


@app.delete("/candidats/{id_candidat}")
def supprimer_candidat(id_candidat: str):

    with driver.session() as session:

        resultat = session.run("""
            MATCH (c:Candidat {idCandidat: $id})
            DETACH DELETE c
            RETURN $id AS id
        """, id=id_candidat).single()

        if resultat is None:
            raise HTTPException(
                status_code=404,
                detail="Candidat introuvable"
            )

    return {
        "message": "Candidat supprimé avec succès",
        "idCandidat": id_candidat
    }


@app.post("/offres", status_code=201)
def creer_offre(offre: OffreModel):

    competences = [
        {"nom": competence.nom, "niveauRequis": competence.niveauRequis}
        for competence in offre.competences
    ]

    with driver.session() as session:

        def creer_offre_transaction(tx):

            offre_existante = tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                RETURN o.idOffre AS idOffre
                LIMIT 1
            """, idOffre=offre.idOffre).single()

            if offre_existante is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Une offre avec cet identifiant existe déjà"
                )

            metier_existant = tx.run("""
                MATCH (m:Metier {idMetier: $idMetier})
                RETURN m.idMetier AS idMetier
                LIMIT 1
            """, idMetier=offre.idMetier).single()

            if metier_existant is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Métier introuvable : {offre.idMetier}"
                )

            noms_competences = [competence["nom"] for competence in competences]
            resultat_competences = tx.run("""
                MATCH (comp:Competence)
                WHERE comp.nom IN $nomsCompetences
                RETURN collect(DISTINCT comp.nom) AS noms
            """, nomsCompetences=noms_competences).single()
            competences_existantes = set(resultat_competences["noms"])
            competences_inconnues = sorted(
                set(noms_competences) - competences_existantes
            )

            if competences_inconnues:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "message": "Compétence introuvable dans Neo4j",
                        "competences": competences_inconnues
                    }
                )

            tx.run("""
                CREATE (o:Offre {
                    idOffre: $idOffre,
                    titre: $titre,
                    entreprise: $entreprise,
                    ville: $ville,
                    typeContrat: $typeContrat,
                    description: $description
                })
            """,
            idOffre=offre.idOffre,
            titre=offre.titre,
            entreprise=offre.entreprise,
            ville=offre.ville,
            typeContrat=offre.typeContrat,
            description=offre.description
            )

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                MATCH (m:Metier {idMetier: $idMetier})
                MERGE (o)-[:CONCERNE]->(m)
            """,
            idOffre=offre.idOffre,
            idMetier=offre.idMetier
            )

            if competences:
                tx.run("""
                    MATCH (o:Offre {idOffre: $idOffre})
                    UNWIND $competences AS competence
                    MATCH (comp:Competence {nom: competence.nom})
                    MERGE (o)-[r:REQUIERT]->(comp)
                    SET r.niveauRequis = competence.niveauRequis
                """,
                idOffre=offre.idOffre,
                competences=competences
                )

        session.execute_write(creer_offre_transaction)

    return {
        "message": "Offre créée avec succès",
        "idOffre": offre.idOffre
    }


@app.put("/offres/{id_offre}")
def modifier_offre(id_offre: str, offre: OffreModel):

    if id_offre != offre.idOffre:
        raise HTTPException(
            status_code=400,
            detail="L'identifiant dans l'URL ne correspond pas à celui du corps."
        )

    competences = [
        {"nom": competence.nom, "niveauRequis": competence.niveauRequis}
        for competence in offre.competences
    ]

    with driver.session() as session:

        def modifier_offre_transaction(tx):

            resultat_offre = tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                RETURN o.idOffre AS idOffre
                LIMIT 1
            """, idOffre=id_offre).single()

            if resultat_offre is None:
                raise HTTPException(
                    status_code=404,
                    detail="Offre introuvable"
                )

            metier_existant = tx.run("""
                MATCH (m:Metier {idMetier: $idMetier})
                RETURN m.idMetier AS idMetier
                LIMIT 1
            """, idMetier=offre.idMetier).single()

            if metier_existant is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Métier introuvable : {offre.idMetier}"
                )

            noms_competences = [competence["nom"] for competence in competences]
            resultat_competences = tx.run("""
                MATCH (comp:Competence)
                WHERE comp.nom IN $nomsCompetences
                RETURN collect(DISTINCT comp.nom) AS noms
            """, nomsCompetences=noms_competences).single()
            competences_existantes = set(resultat_competences["noms"])
            competences_inconnues = sorted(
                set(noms_competences) - competences_existantes
            )

            if competences_inconnues:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "message": "Compétence introuvable dans Neo4j",
                        "competences": competences_inconnues
                    }
                )

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                SET o.titre = $titre,
                    o.entreprise = $entreprise,
                    o.ville = $ville,
                    o.typeContrat = $typeContrat,
                    o.description = $description
            """,
            idOffre=id_offre,
            titre=offre.titre,
            entreprise=offre.entreprise,
            ville=offre.ville,
            typeContrat=offre.typeContrat,
            description=offre.description
            )

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                OPTIONAL MATCH (o)-[r:CONCERNE]->()
                DELETE r
            """, idOffre=id_offre)

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                OPTIONAL MATCH (o)-[r:REQUIERT]->()
                DELETE r
            """, idOffre=id_offre)

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                MATCH (m:Metier {idMetier: $idMetier})
                MERGE (o)-[:CONCERNE]->(m)
            """,
            idOffre=id_offre,
            idMetier=offre.idMetier
            )

            if competences:
                tx.run("""
                    MATCH (o:Offre {idOffre: $idOffre})
                    UNWIND $competences AS competence
                    MATCH (comp:Competence {nom: competence.nom})
                    MERGE (o)-[r:REQUIERT]->(comp)
                    SET r.niveauRequis = competence.niveauRequis
                """,
                idOffre=id_offre,
                competences=competences
                )

        session.execute_write(modifier_offre_transaction)

    return {
        "message": "Offre modifiée avec succès",
        "idOffre": id_offre
    }


@app.delete("/offres/{id_offre}")
def supprimer_offre(id_offre: str):

    with driver.session() as session:

        resultat = session.run("""
            MATCH (o:Offre {idOffre: $id})
            DETACH DELETE o
            RETURN $id AS id
        """, id=id_offre).single()

        if resultat is None:
            raise HTTPException(
                status_code=404,
                detail="Offre introuvable"
            )

    return {
        "message": "Offre supprimée avec succès",
        "idOffre": id_offre
    }


# ==========================================
# SHUTDOWN
# ==========================================

@app.on_event("shutdown")
def fermer_connexion():

    driver.close()