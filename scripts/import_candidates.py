import json
import random
import sys
from pathlib import Path

# Allow "python scripts/<name>.py": make the project root importable so the
# shared configuration (app/config.py) can be used.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import ConfigurationError, create_neo4j_driver  # noqa: E402


# -----------------------------
# Neo4j connection
# -----------------------------
# Credentials: NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD (see app/config.py).
try:
    driver = create_neo4j_driver()
except ConfigurationError as erreur:
    sys.exit(f"Erreur de configuration : {erreur}")


# -----------------------------
# Import function
# -----------------------------
def importer_candidats(tx, candidats):

    for candidat in candidats:

        tx.run("""
            MERGE (c:Candidat {idCandidat: $idCandidat})
            SET c.nom = $nom,
                c.prenom = $prenom,
                c.email = $email,
                c.ville = $ville,
                c.anneesExperience = $anneesExperience,
                c.niveauEtude = $niveauEtude
        """,
        idCandidat=candidat["idCandidat"],
        nom=candidat["nom"],
        prenom=candidat["prenom"],
        email=candidat["email"],
        ville=candidat["ville"],
        anneesExperience=candidat["anneesExperience"],
        niveauEtude=candidat["niveauEtude"]
        )

        for competence in candidat["competences"]:

            niveau = random.choice([
                "Débutant",
                "Intermédiaire",
                "Avancé"
            ])

            tx.run("""
                MATCH (c:Candidat {idCandidat: $idCandidat})
                MATCH (comp:Competence {nom: $nomCompetence})
                MERGE (c)-[r:POSSEDE]->(comp)
                SET r.niveau = $niveau
            """,
            idCandidat=candidat["idCandidat"],
            nomCompetence=competence,
            niveau=niveau
            )


# -----------------------------
# Read JSON
# -----------------------------
fichier = Path("data/candidates.json")

with open(fichier, "r", encoding="utf-8") as f:
    candidats = json.load(f)


# -----------------------------
# Execute import
# -----------------------------
with driver.session() as session:

    session.execute_write(importer_candidats, candidats)


driver.close()

print("Importation des candidats terminée avec succès !")