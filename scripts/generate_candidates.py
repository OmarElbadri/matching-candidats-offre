import random
import json
import re
import unicodedata
from pathlib import Path


# -----------------------------
# Fonction de création candidat
# -----------------------------
def nettoyer_nom(nom):
    nom = unicodedata.normalize("NFKD", nom)
    nom = nom.encode("ascii", "ignore").decode("ascii")
    nom = re.sub(r"[^a-zA-Z0-9]", "", nom)
    return nom.lower()


def creer_candidat(id_candidat, nom, prenom, ville, annees_experience, niveau_etude, competences):

    candidat = {
        "idCandidat": id_candidat,
        "nom": nom,
        "prenom": prenom,
        "email": f"{nettoyer_nom(prenom)}.{nettoyer_nom(nom)}@example.com",
        "ville": ville,
        "anneesExperience": annees_experience,
        "niveauEtude": niveau_etude,
        "competences": competences,
    }

    return candidat


# -----------------------------
# Données de base
# -----------------------------

villes = ["Casablanca", "Rabat", "Marrakech", "Fes", "Tanger", "Agadir", "Beni Mellal"]

niveaux_etude = ["Bac", "Licence", "Master", "Doctorat"]

noms = [
    "Alami", "Benali", "Idrissi", "Alaoui", "Berrada",
    "Tazi", "Amrani", "Fassi", "Cherkaoui", "Naji",
    "Benjelloun", "Bennani", "Lahlou", "Chraibi", "Kabbaj",
    "El Mansouri", "El Fassi", "Belhaj", "Tahiri", "Ouazzani",
    "Mouline", "Bouzid", "Kadiri", "Slaoui", "Rami",
    "El Amrani", "Haddad", "Mokhtari", "Saidi", "Khalil",
    "Abkari", "Ait Lahcen", "Daoudi", "Jebli", "Mernissi",
    "Zniber", "Lamrani", "Boulahya", "El Khayat", "Benkirane"
]

prenoms = [
    "Youssef", "Mohamed", "Omar", "Salma", "Sara",
    "Adam", "Yassine", "Imane", "Hamza", "Aya",
    "Amine", "Anas", "Mehdi", "Ayoub", "Hicham",
    "Khalid", "Said", "Rachid", "Bilal", "Zakaria",
    "Soufiane", "Nabil", "Ilyas", "Mouad", "Abdelilah",
    "Meryem", "Fatima", "Khadija", "Nour", "Zineb",
    "Hajar", "Sanae", "Chaimae", "Oumaima", "Ikram",
    "Malak", "Rania", "Marwa", "Dounia", "Asmae",
    "Badr", "Reda", "Taha", "Fouad", "Karim",
    "Jamal", "Samir", "Mounir", "Abderrahim", "Amina"
]


# -----------------------------
# 50 Compétences
# -----------------------------

competences = [
    # Développement
    "Python", "Java", "JavaScript", "PHP", "C", "C++",
    "C#", "HTML", "CSS", "React", "Node.js", "FastAPI",

    # Bases de données
    "SQL", "MySQL", "PostgreSQL", "MongoDB", "Neo4j",
    "Redis", "Modélisation de bases de données",
    "Administration de bases de données",

    # Data / IA
    "Pandas", "NumPy", "Matplotlib", "Power BI", "Tableau",
    "Machine Learning", "Scikit-learn", "Analyse de données",

    # Réseaux / systèmes
    "Linux", "Windows Server", "Bash", "TCP/IP", "DNS",
    "DHCP", "Cisco", "Virtualisation",

    # DevOps / Cloud
    "Docker", "Kubernetes", "Git", "GitHub", "CI/CD",
    "AWS", "Azure",

    # Cybersécurité
    "Sécurité réseau", "Cryptographie", "OWASP",
    "Pentesting", "Gestion des vulnérabilités",

    # Transversales
    "API REST", "UML"
]


# -----------------------------
# Génération des candidats
# -----------------------------

candidats = []

for i in range(1, 101):

    id_candidat = f"CAND{i:03d}"

    ville = random.choice(villes)
    annees_experience = random.randint(0, 10)
    niveau_etude = random.choice(niveaux_etude)
    nom = random.choice(noms)
    prenom = random.choice(prenoms)

    # Sélection aléatoire de 3 à 10 compétences
    nombre_competences = random.randint(3, 10)

    competences_candidat = random.sample(
        competences,
        nombre_competences
    )

    candidat = creer_candidat(
        id_candidat,
        nom,
        prenom,
        ville,
        annees_experience,
        niveau_etude,
        competences_candidat
    )

    candidats.append(candidat)


# -----------------------------
# Affichage
# -----------------------------

for candidat in candidats:

    print(f"\n{candidat['idCandidat']}")
    print(f"{candidat['prenom']} {candidat['nom']}")
    print(f"Email : {candidat['email']}")
    print(f"Ville : {candidat['ville']}")
    print(f"Expérience : {candidat['anneesExperience']} ans")
    print(f"Niveau : {candidat['niveauEtude']}")
    print(f"Compétences : {', '.join(candidat['competences'])}")


# -----------------------------
# Export JSON
# -----------------------------

dossier_data = Path("data")
dossier_data.mkdir(exist_ok=True)

fichier = dossier_data / "candidates.json"

with open(fichier, "w", encoding="utf-8") as f:
    json.dump(candidats, f, ensure_ascii=False, indent=4)


print("\n" + "=" * 50)
print(f"Nombre total de candidats : {len(candidats)}")
print(f"Fichier sauvegardé : {fichier}")