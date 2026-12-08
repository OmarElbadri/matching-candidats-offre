import sys
from pathlib import Path

# Allow "python scripts/<name>.py": make the project root importable so the
# shared configuration (app/config.py) can be used.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import ConfigurationError, create_neo4j_driver  # noqa: E402


# ==========================================
# NEO4J CONNECTION
# ==========================================

# Credentials: NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD (see app/config.py).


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
# MATCHING
# ==========================================

def rechercher_matching(tx, id_offre):

    # Retrieve offer and required skills with their levels
    resultat_offre = tx.run("""
        MATCH (o:Offre {idOffre: $idOffre})
        MATCH (o)-[r:REQUIERT]->(comp:Competence)
        RETURN o.idOffre AS idOffre,
               o.titre AS titre,
               o.entreprise AS entreprise,
               collect({
                   nom: comp.nom,
                   niveauRequis: r.niveauRequis
               }) AS competencesRequises
    """, idOffre=id_offre)

    offre = resultat_offre.single()

    if offre is None:
        return None

    competences_requises = offre["competencesRequises"]

    if not competences_requises:
        return {
            "offre": dict(offre),
            "candidats": []
        }

    # Retrieve candidates and their skills with mastery levels
    resultat_candidats = tx.run("""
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
               collect(
                   CASE WHEN comp IS NOT NULL THEN {
                       nom: comp.nom,
                       niveau: r.niveau
                   } END
               ) AS competences
    """)

    candidats = []

    for candidat in resultat_candidats:

        # Dictionary: competency name -> mastery level
        competences_candidat = {
            comp["nom"]: comp["niveau"]
            for comp in candidat["competences"]
            if comp is not None
        }

        score_total = 0
        details = []
        competences_communes = []
        competences_manquantes = []
        competences_niveau_insuffisant = []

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

                competences_manquantes.append(
                    nom_competence
                )

            elif satisfaction == 1:

                competences_communes.append(
                    nom_competence
                )

            else:

                competences_niveau_insuffisant.append(
                    nom_competence
                )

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
            # Professions exercised (EXERCE.score != matching score)
            "metiers": sorted(
                candidat["metiers"],
                key=lambda metier: metier["nom"] or ""
            ),
            "score": round(score, 2),
            "competencesSatisfaites": competences_communes,
            "competencesManquantes": competences_manquantes,
            "competencesNiveauInsuffisant": competences_niveau_insuffisant,
            "details": details
        })

    # Rank candidates
    candidats.sort(
        key=lambda candidat: candidat["score"],
        reverse=True
    )

    return {
        "offre": {
            "idOffre": offre["idOffre"],
            "titre": offre["titre"],
            "entreprise": offre["entreprise"],
            "competencesRequises": competences_requises
        },
        "candidats": candidats
    }


# ==========================================
# DISPLAY
# ==========================================

def afficher_resultats(resultats):

    offre = resultats["offre"]

    print("\n" + "=" * 70)
    print("OFFRE SELECTIONNEE")
    print("=" * 70)

    print(f"ID : {offre['idOffre']}")
    print(f"Titre : {offre['titre']}")
    print(f"Entreprise : {offre['entreprise']}")

    print("\nCompétences requises :")

    for competence in offre["competencesRequises"]:

        print(
            f" - {competence['nom']} "
            f"(niveau requis : {competence['niveauRequis']})"
        )

    print("\n" + "=" * 70)
    print("CLASSEMENT DES CANDIDATS")
    print("=" * 70)

    for rang, candidat in enumerate(
        resultats["candidats"],
        start=1
    ):

        print(f"\n#{rang} - {candidat['prenom']} {candidat['nom']}")
        print(f"ID : {candidat['id']}")
        print(f"Ville : {candidat['ville']}")
        print(f"Expérience : {candidat['experience']} ans")
        print(f"Niveau d'étude : {candidat['niveauEtude']}")
        print(
            "Métier(s) exercé(s) : "
            + (
                ", ".join(
                    metier["nom"]
                    + (
                        f" (score EXERCE : {metier['score']})"
                        if metier.get("score") is not None
                        else ""
                    )
                    for metier in candidat["metiers"]
                )
                if candidat["metiers"]
                else "Aucun"
            )
        )
        print(f"Score : {candidat['score']} %")

        print(
            "Compétences satisfaites : "
            + (
                ", ".join(candidat["competencesSatisfaites"])
                if candidat["competencesSatisfaites"]
                else "Aucune"
            )
        )

        print(
            "Compétences manquantes : "
            + (
                ", ".join(candidat["competencesManquantes"])
                if candidat["competencesManquantes"]
                else "Aucune"
            )
        )

        print(
            "Compétences avec niveau insuffisant : "
            + (
                ", ".join(
                    candidat["competencesNiveauInsuffisant"]
                )
                if candidat["competencesNiveauInsuffisant"]
                else "Aucune"
            )
        )


# ==========================================
# MAIN
# ==========================================

def main():

    try:
        driver = create_neo4j_driver()
    except ConfigurationError as erreur:
        sys.exit(f"Erreur de configuration : {erreur}")

    try:

        with driver.session() as session:

            print("\nListe des offres disponibles:\n")

            offres = session.run("""
                MATCH (o:Offre)
                RETURN o.idOffre AS id,
                       o.titre AS titre,
                       o.entreprise AS entreprise
                ORDER BY o.idOffre
            """)

            for offre in offres:

                print(
                    f"{offre['id']} | "
                    f"{offre['titre']} | "
                    f"{offre['entreprise']}"
                )

            id_offre = input(
                "\nEntrez l'identifiant de l'offre: "
            ).strip().upper()

            resultats = session.execute_read(
                rechercher_matching,
                id_offre
            )

            if resultats is None:

                print("\nOffre introuvable.")

            else:

                afficher_resultats(resultats)

    finally:

        driver.close()


if __name__ == "__main__":
    main()