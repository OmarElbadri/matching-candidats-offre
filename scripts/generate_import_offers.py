import random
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
# COMPETENCIES BY PROFESSION
# ==========================================

metiers_competences = {

    "MET001": [
        "HTML", "CSS", "JavaScript", "React", "Node.js",
        "PHP", "Python", "Java", "Git", "API REST", "UML"
    ],

    "MET002": [
        "Python", "Java", "PHP", "Node.js", "FastAPI",
        "SQL", "PostgreSQL", "MySQL", "Git", "API REST"
    ],

    "MET003": [
        "Java", "JavaScript", "React", "C#", "C++",
        "Git", "UML", "API REST"
    ],

    "MET004": [
        "SQL", "Python", "Pandas", "NumPy", "Matplotlib",
        "Power BI", "Tableau", "Analyse de données"
    ],

    "MET005": [
        "Python", "Pandas", "NumPy", "Machine Learning",
        "Scikit-learn", "Matplotlib", "Analyse de données", "SQL"
    ],

    "MET006": [
        "SQL", "MySQL", "PostgreSQL", "MongoDB", "Redis",
        "Administration de bases de données",
        "Modélisation de bases de données", "Linux"
    ],

    "MET007": [
        "TCP/IP", "DNS", "DHCP", "Cisco", "Linux",
        "Windows Server", "Sécurité réseau", "Virtualisation"
    ],

    "MET008": [
        "Linux", "Windows Server", "Bash", "Virtualisation",
        "Docker", "Git", "TCP/IP"
    ],

    "MET009": [
        "Docker", "Kubernetes", "Linux", "Git", "GitHub",
        "CI/CD", "AWS", "Azure", "Bash"
    ],

    "MET010": [
        "Sécurité réseau", "Cryptographie", "OWASP",
        "Pentesting", "Gestion des vulnérabilités",
        "Linux", "TCP/IP"
    ]
}


# ==========================================
# METIER NAMES
# ==========================================

metiers = {
    "MET001": "Développeur Web",
    "MET002": "Développeur Backend",
    "MET003": "Développeur Mobile",
    "MET004": "Data Analyst",
    "MET005": "Data Scientist",
    "MET006": "Administrateur de bases de données",
    "MET007": "Administrateur Réseau",
    "MET008": "Administrateur Système",
    "MET009": "DevOps Engineer",
    "MET010": "Cybersécurité Analyst"
}


# ==========================================
# OFFER DATA
# ==========================================

entreprises = [
    "Atlas Digital", "TechNova", "Morocco Solutions",
    "DataVision", "CloudWay", "NextGen IT",
    "SmartTech", "Digital Horizon", "CyberShield",
    "WebCore", "Innovate Maroc", "TechBridge",
    "BlueStack", "FutureLabs", "NetSecure"
]

villes = [
    "Casablanca", "Rabat", "Marrakech",
    "Fes", "Tanger", "Agadir", "Beni Mellal"
]

types_contrat = [
    "CDI", "CDD", "Stage", "Freelance"
]

niveaux_requis = [
    "Débutant", "Intermédiaire", "Avancé"
]


# ==========================================
# OFFER TITLES AND DESCRIPTIONS
# ==========================================

titres = {
    "MET001": [
        "Développeur Web",
        "Développeur Frontend",
        "Développeur Full Stack"
    ],

    "MET002": [
        "Développeur Backend",
        "Ingénieur Backend",
        "Développeur API"
    ],

    "MET003": [
        "Développeur Mobile",
        "Développeur Android",
        "Développeur Applications"
    ],

    "MET004": [
        "Data Analyst",
        "Analyste BI",
        "Analyste de données"
    ],

    "MET005": [
        "Data Scientist",
        "Ingénieur Machine Learning",
        "Analyste IA"
    ],

    "MET006": [
        "Administrateur DBA",
        "Administrateur de bases de données",
        "Database Engineer"
    ],

    "MET007": [
        "Administrateur Réseau",
        "Ingénieur Réseau",
        "Network Engineer"
    ],

    "MET008": [
        "Administrateur Système",
        "Ingénieur Système",
        "System Administrator"
    ],

    "MET009": [
        "DevOps Engineer",
        "Cloud Engineer",
        "Ingénieur DevOps"
    ],

    "MET010": [
        "Analyste Cybersécurité",
        "Ingénieur Sécurité",
        "Security Analyst"
    ]
}


# ==========================================
# GENERATE 30 OFFERS
# ==========================================

offres = []

for i in range(1, 31):

    id_offre = f"OFF{i:03d}"

    id_metier = random.choice(list(metiers.keys()))

    competences_disponibles = metiers_competences[id_metier]

    nombre_competences = random.randint(
        3,
        min(6, len(competences_disponibles))
    )

    competences_requises = random.sample(
        competences_disponibles,
        nombre_competences
    )

    offre = {
        "idOffre": id_offre,
        "titre": random.choice(titres[id_metier]),
        "entreprise": random.choice(entreprises),
        "ville": random.choice(villes),
        "typeContrat": random.choice(types_contrat),
        "description": (
            f"Nous recherchons un professionnel pour le poste de "
            f"{metiers[id_metier]}. Le candidat devra posséder les "
            f"compétences nécessaires et contribuer aux projets "
            f"de notre entreprise."
        ),
        "idMetier": id_metier,
        "competences": competences_requises
    }

    offres.append(offre)


# ==========================================
# IMPORT INTO NEO4J
# ==========================================

def importer_offres(tx, offres):

    for offre in offres:

        # Create or update the offer
        tx.run("""
            MERGE (o:Offre {idOffre: $idOffre})
            SET o.titre = $titre,
                o.entreprise = $entreprise,
                o.ville = $ville,
                o.typeContrat = $typeContrat,
                o.description = $description
        """,
        idOffre=offre["idOffre"],
        titre=offre["titre"],
        entreprise=offre["entreprise"],
        ville=offre["ville"],
        typeContrat=offre["typeContrat"],
        description=offre["description"]
        )

        # Connect offer to profession
        tx.run("""
            MATCH (o:Offre {idOffre: $idOffre})
            MATCH (m:Metier {idMetier: $idMetier})
            MERGE (o)-[:CONCERNE]->(m)
        """,
        idOffre=offre["idOffre"],
        idMetier=offre["idMetier"]
        )

        # Connect offer to required competencies
        for competence in offre["competences"]:

            niveau = random.choice(niveaux_requis)

            tx.run("""
                MATCH (o:Offre {idOffre: $idOffre})
                MATCH (comp:Competence {nom: $nomCompetence})
                MERGE (o)-[r:REQUIERT]->(comp)
                SET r.niveauRequis = $niveau
            """,
            idOffre=offre["idOffre"],
            nomCompetence=competence,
            niveau=niveau
            )


# ==========================================
# EXECUTION
# ==========================================

try:
    driver = create_neo4j_driver()
except ConfigurationError as erreur:
    sys.exit(f"Erreur de configuration : {erreur}")

try:

    with driver.session() as session:

        session.execute_write(importer_offres, offres)

    print("Importation des offres terminée avec succès !")

finally:

    driver.close()


# ==========================================
# DISPLAY RESULTS
# ==========================================

for offre in offres:

    print("\n" + "=" * 50)

    print(f"ID : {offre['idOffre']}")
    print(f"Titre : {offre['titre']}")
    print(f"Entreprise : {offre['entreprise']}")
    print(f"Ville : {offre['ville']}")
    print(f"Contrat : {offre['typeContrat']}")
    print(f"Métier : {metiers[offre['idMetier']]}")
    print(f"Compétences : {', '.join(offre['competences'])}")

print(f"\nTotal offres générées : {len(offres)}")