# TalentMatch

**TalentMatch** est une plateforme d'aide au recrutement. Elle met en relation des candidats et des offres d'emploi à partir de leurs compétences et de leur niveau de maîtrise.

Le projet repose sur **Neo4j** pour stocker les données sous forme de graphe, **FastAPI** pour exposer une API REST et **Streamlit** pour l'interface web.

## 1. Objectif du projet

TalentMatch aide les recruteurs à repérer les candidats qui correspondent le mieux à une offre d'emploi.

Pour chaque offre, l'application compare les compétences demandées à celles des candidats et calcule un score de correspondance. Elle affiche ensuite un classement, avec pour chaque candidat les compétences maîtrisées, celles à renforcer et celles qui manquent.

La plateforme permet aussi de gérer les candidats et les offres (création, consultation, modification et suppression).

## 2. Architecture

```text
   Navigateur
       |
       | HTTP
       v
+------------------------------+
| Streamlit                    |
| streamlit_app.py, port 8501  |
+------------------------------+
       |
       | HTTP / JSON (requests)
       v
+------------------------------+        +------------------------------+
| FastAPI                      |        | Scripts Python               |
| app/main.py, port 8000       |        | scripts/*.py                 |
+------------------------------+        +------------------------------+
       |                                       |
       | Bolt (pilote Neo4j)                   | Bolt (pilote Neo4j)
       v                                       |
+------------------------------+               |
| Neo4j                        | <-------------+
| port 7687 (Bolt)             |
| port 7474 (HTTP, Browser)    |
+------------------------------+
```

Rôle de chaque partie :

- `app/config.py` : configuration commune de la connexion à Neo4j, chargée depuis le fichier `.env`. L'API et les scripts l'utilisent.
- `app/main.py` : API REST qui gère les candidats, les offres, les recherches et le matching.
- `streamlit_app.py` : interface web du recruteur. Elle passe toujours par l'API et ne se connecte jamais directement à Neo4j.
- `scripts/` : scripts Python pour générer, importer, exporter, reconstruire et analyser les données.

## 3. Technologies utilisées

| Composant | Rôle | Versions validées |
|---|---|---|
| Python | Langage de programmation | 3.10 |
| FastAPI et Uvicorn | API REST | FastAPI 0.115 à 0.162, Uvicorn 0.30 à 0.54 |
| Pydantic | Validation des données | 2.7 à 2.14 |
| Streamlit | Interface web | 1.50 à 1.65 |
| Requests | Appels de Streamlit vers FastAPI | 2.31 à 2.34 |
| Neo4j (pilote Python) | Connexion à la base de données | 5.20 à 6.4 |
| python-dotenv | Chargement des variables d'environnement | 1.0 à 1.2 |
| Neo4j (serveur) | Base de données graphe | 2026.10, avec Java 21 |

## 4. Modèle de données Neo4j

Le graphe contient quatre types de nœuds : `Candidat`, `Competence`, `Offre` et `Metier`.

### Nœuds

| Label | Propriétés |
|---|---|
| `Candidat` | `idCandidat`, `nom`, `prenom`, `email`, `ville`, `anneesExperience`, `niveauEtude` |
| `Competence` | `idCompetence`, `nom`, `categorie`, `description` |
| `Offre` | `idOffre`, `titre`, `entreprise`, `ville`, `typeContrat`, `description` |
| `Metier` | `idMetier`, `nom`, `domaine`, `description` |

### Relations

| Relation | Propriété | Signification |
|---|---|---|
| `(Candidat)-[:POSSEDE]->(Competence)` | `niveau` | Compétence du candidat et niveau de maîtrise (`Débutant`, `Intermédiaire`, `Avancé`) |
| `(Offre)-[:REQUIERT]->(Competence)` | `niveauRequis` | Compétence demandée par l'offre et niveau attendu |
| `(Candidat)-[:EXERCE]->(Metier)` | `score` | Métier exercé par le candidat (un candidat peut en avoir plusieurs) |
| `(Offre)-[:CONCERNE]->(Metier)` | Pas de propriété | Métier de l'offre (un seul par offre) |

Le métier d'une offre (`CONCERNE`) et les métiers exercés par un candidat (`EXERCE`) sont deux informations indépendantes. L'application les affiche séparément.

### Convention de `EXERCE.score`

Dans les données actuelles, les 219 relations `EXERCE` ont un score entier compris entre 1 et 4. La convention observée est la suivante :

- `score` est le nombre de compétences du candidat demandées par au moins une offre liée à ce métier (via `CONCERNE`, puis `REQUIERT`).
- Chaque candidat est relié aux métiers pour lesquels ce score est le plus élevé, ex æquo compris.

Cette règle a été observée sur 99 candidats sur 100. Le centième, `CAND100`, n'a aucune relation `EXERCE`.

Ce score n'a rien à voir avec le score de matching d'une offre : l'algorithme de correspondance ne l'utilise pas.

Règles en vigueur :

- Les 219 relations existantes et leurs scores sont conservés tels quels. Aucun script ne les recalcule.
- La reconstruction décrite à la section 8 recopie ces relations et leurs scores à l'identique.
- `CAND100` reste sans métier.
- Les formulaires permettent de saisir un score entier facultatif, sans vérifier qu'il respecte la convention ci-dessus.
- Une modification qui ne transmet pas de nouveau score conserve le score existant.

**Amélioration envisagée :** proposer ou contrôler ce score lors de la saisie, voire le calculer automatiquement, une fois la règle métier validée.

## 5. Fonctionnement du matching

Le matching compare les compétences demandées par une offre à celles de chaque candidat, en tenant compte du niveau de maîtrise.

Grille de satisfaction :

| Niveau du candidat / niveau requis | Débutant | Intermédiaire | Avancé |
|---|---|---|---|
| Absent | 0 | 0 | 0 |
| Débutant | 1 | 0,5 | 0,25 |
| Intermédiaire | 1 | 1 | 0,5 |
| Avancé | 1 | 1 | 1 |

**Score de correspondance :** moyenne des satisfactions sur toutes les compétences requises, multipliée par 100 et arrondie à deux décimales.

Les candidats sont classés du score le plus élevé au plus faible. À score égal, ils sont départagés par leur identifiant, ce qui donne un ordre stable et reproductible.

Chaque compétence demandée est rangée dans l'une de ces trois catégories :

- **Satisfaite :** le candidat a le niveau requis ou un niveau supérieur.
- **À renforcer :** le candidat a la compétence, mais à un niveau insuffisant.
- **Manquante :** la compétence n'apparaît pas dans son profil.

L'API (`GET /matching/{id_offre}`) et le script `scripts/matching_engine.py` utilisent le même algorithme et donnent donc les mêmes résultats.

## 6. Installation

Prérequis :

- Ubuntu, ou Ubuntu sous WSL.
- Python 3.10 ou plus récent.
- Neo4j installé comme service systemd (`neo4j`).
- Java 21 pour Neo4j. Si une autre version de Java est la version par défaut du système (par exemple Java 11 pour une autre application), définissez `JAVA_HOME` pour le seul service Neo4j avec un override systemd, sans changer la version par défaut :

```bash
sudo mkdir -p /etc/systemd/system/neo4j.service.d
printf '[Service]\nEnvironment="JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64"\n' | sudo tee /etc/systemd/system/neo4j.service.d/java21.conf
sudo systemctl daemon-reload
sudo systemctl restart neo4j
```

Depuis le répertoire du projet, créez l'environnement virtuel et installez les dépendances :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 7. Configuration de la connexion Neo4j

Les identifiants Neo4j ne figurent jamais dans le code. L'application lit trois variables d'environnement :

- `NEO4J_URI` : adresse de la base.
- `NEO4J_USER` : nom d'utilisateur.
- `NEO4J_PASSWORD` : mot de passe.

`app/config.py` les charge depuis le fichier `.env` situé à la racine du projet. Pour le créer :

```bash
cp .env.example .env
chmod 600 .env
```

Renseignez ensuite les vraies informations de connexion dans `.env`.

À savoir :

- Une variable déjà définie dans l'environnement système est prioritaire sur le fichier `.env`.
- Si une variable obligatoire manque, l'API, les scripts et `start.sh` s'arrêtent avec un message qui indique laquelle.
- `.env` est ignoré par Git. Seul `.env.example`, qui contient des valeurs fictives, est versionné.

## 8. Gestion des données Neo4j

Cette section explique comment reconstruire une base à partir des données du projet, vérifier son contenu et utiliser les scripts de génération.

### 8.1. Reconstruire une base à partir de l'export complet

`data/graph_export.json` contient tout le graphe de référence : nœuds, relations et propriétés.

| Nœud | Nombre | Identifiant |
|---|---|---|
| `Competence` | 50 | `idCompetence` (`COMP001`...) |
| `Metier` | 10 | `idMetier` (`MET001`...) |
| `Candidat` | 100 | `idCandidat` |
| `Offre` | 30 | `idOffre` |

| Relation | Nombre | Propriété |
|---|---|---|
| `POSSEDE` | 630 | `niveau` |
| `REQUIERT` | 142 | `niveauRequis` |
| `EXERCE` | 219 | `score` (entier) |
| `CONCERNE` | 30 | Pas de propriété |

Le fichier contient aussi ces comptes et une empreinte SHA-256 qui permet de vérifier son intégrité.

Une base reconstruite depuis cet export contient exactement les mêmes données, donc les mêmes scores et le même classement de matching. Les scripts de génération aléatoire de la section 8.3 ne le garantissent pas.

**Données anonymisées**

Les données publiées forment un jeu de démonstration. Le candidat `CAND100` a été anonymisé dans les deux fichiers JSON, `data/graph_export.json` et `data/candidates.json` :

- Prénom : `Candidat`
- Nom : `CAND100`
- E-mail : `cand100@example.com`
- Ville : `Non renseignée`

L'export le signale dans `meta.anonymisation`. L'identifiant du candidat, ses compétences, ses relations, ses scores `EXERCE` et ses résultats de matching sont inchangés.

Si une base d'origine contient d'autres valeurs pour ces quatre propriétés, `--verifier` signalera une différence sur ce seul nœud.

**Étapes de reconstruction**

1. Installez Neo4j, démarrez une base vide et définissez le mot de passe de l'utilisateur `neo4j`.
2. Configurez `.env` pour cette base.
3. Depuis la racine du projet, environnement virtuel activé, vérifiez d'abord la base :

```bash
python scripts/rebuild_graph.py --cible bolt://localhost:7687 --verifier
```

Cette commande travaille en lecture seule et liste les différences avec l'export.

4. Lancez ensuite la reconstruction :

```bash
python scripts/rebuild_graph.py --cible bolt://localhost:7687
```

`--cible` doit être identique à `NEO4J_URI` : c'est la confirmation explicite de la base qui sera modifiée.

**Fonctionnement du script**

Avant toute écriture, le script vérifie l'export : empreinte, unicité des identifiants et présence des deux extrémités de chaque relation. Ensuite, il :

- crée les contraintes d'unicité (`IF NOT EXISTS`) sur `Candidat.idCandidat`, `Offre.idOffre`, `Metier.idMetier`, `Competence.idCompetence` et `Competence.nom` ;
- importe les nœuds et les relations en une seule transaction, avec `MERGE` sur les identifiants pour éviter les doublons ;
- relit toute la base et la compare à l'export (nœuds, relations, propriétés et empreinte).

Il n'affiche **SUCCÈS** que si tout est identique.

**Garde-fous**

- Une base déjà identique à l'export n'est pas réécrite.
- Une base qui ne contient qu'une partie identique de l'export n'est complétée qu'avec l'option `--reprendre`.
- Une base qui contient d'autres données ou des valeurs différentes est refusée, sans aucune écriture.

**Mettre à jour l'export**

Pour exporter le graphe de la base configurée :

```bash
python scripts/export_graph.py
```

Le script lit la base en lecture seule et met à jour `data/graph_export.json`.

Attention : un nouvel export recopie les données réelles de la base, sans anonymisation. Avant de le versionner, vérifiez qu'il ne contient aucune information personnelle (noms, adresses e-mail, villes) et anonymisez-le si besoin.

### 8.2. Contraintes d'unicité sur une base existante

`rebuild_graph.py` crée les cinq contraintes d'unicité lors de la reconstruction d'une base neuve. Sur une base existante, `--verifier` signale celles qui manquent, sans rien modifier.

Avant d'ajouter une contrainte, vérifiez qu'il n'y a ni doublon ni valeur manquante :

```cypher
SHOW CONSTRAINTS;

MATCH (c:Competence)
WITH c.idCompetence AS v, count(*) AS n
WHERE n > 1
RETURN v, n;

MATCH (c:Competence)
WITH c.nom AS v, count(*) AS n
WHERE n > 1
RETURN v, n;

MATCH (c:Competence)
WHERE c.idCompetence IS NULL OR c.nom IS NULL
RETURN count(c);
```

### 8.3. Scripts de génération d'origine

Ces scripts génèrent un nouveau jeu de données de test.

**Attention : ils écrivent dans la base Neo4j. Ne les lancez pas sur une base déjà remplie.** Les niveaux des compétences et les niveaux requis sont tirés au hasard : les données et les résultats du matching changeraient.

Ils ne créent ni les nœuds `Competence` et `Metier`, qui doivent déjà exister, ni les relations `EXERCE`.

```bash
python scripts/generate_candidates.py
python scripts/import_candidates.py
python scripts/generate_import_offers.py
```

- `generate_candidates.py` génère `data/candidates.json` et écrase le fichier existant.
- `import_candidates.py` importe les candidats et leurs compétences, avec des niveaux tirés au hasard.
- `generate_import_offers.py` génère et importe les offres, avec des niveaux requis tirés au hasard.

Les données générées sont fictives : les noms sont générés automatiquement et les adresses e-mail utilisent le domaine `@example.com`.

## 9. Démarrage de l'application

Depuis la racine du projet :

```bash
./start.sh
```

Le script démarre les services dans l'ordre :

1. Il vérifie que Neo4j fonctionne. Si besoin, il démarre le service et attend que les ports 7474 et 7687 soient ouverts.
2. Il vérifie la configuration `.env`, puis démarre FastAPI si le port 8000 est libre.
3. Il démarre Streamlit si le port 8501 est libre.
4. Il vérifie que chaque service répond et que l'API interroge bien Neo4j.

Les services déjà démarrés sont réutilisés, pour ne pas lancer plusieurs instances.

En cas d'échec, le script indique le problème et affiche les dernières lignes de `api.log` et `streamlit.log`. Il n'annonce jamais de réussite si un service n'a pas démarré.

**Démarrage manuel**

Les services peuvent aussi être lancés séparément :

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

.venv/bin/streamlit run streamlit_app.py --server.port 8501
```

## 10. URLs locales

| Interface | URL |
|---|---|
| Application Streamlit | http://localhost:8501 |
| API FastAPI | http://127.0.0.1:8000 |
| Documentation interactive de l'API (Swagger) | http://127.0.0.1:8000/docs |
| Neo4j Browser | http://localhost:7474 |

## 11. Fonctionnalités

### Matching des candidats

Le recruteur choisit une offre. L'application affiche ses informations (entreprise, ville, type de contrat, métier de l'offre et description), calcule le score de correspondance de chaque candidat et présente le classement.

Le recruteur peut ensuite :

- filtrer les candidats selon un score minimum ;
- consulter la fiche de chaque candidat : ville, expérience, formation, métiers exercés et score de correspondance ;
- ouvrir le profil détaillé d'un candidat ;
- comparer les compétences requises à celles du candidat ;
- repérer les compétences maîtrisées, à renforcer et manquantes.

Après une première analyse, les résultats se rechargent automatiquement quand une autre offre est sélectionnée.

### Gestion des candidats

La liste des candidats peut être filtrée par nom, ville ou niveau d'études, et chaque profil consulté en détail. Le recruteur peut aussi :

- ajouter un candidat ;
- modifier ses informations personnelles ;
- ajouter ou modifier ses compétences et leurs niveaux ;
- lui associer un ou plusieurs métiers, avec leur score `EXERCE` ;
- supprimer un candidat, après confirmation ;
- rechercher les candidats qui possèdent toutes les compétences sélectionnées ;
- rechercher les candidats par métier.

### Gestion des offres

Les offres sont consultables avec leurs détails et leur description complète. Le recruteur peut :

- ajouter une offre ;
- modifier ses informations ;
- définir son métier ;
- ajouter les compétences requises et leurs niveaux ;
- supprimer une offre, après confirmation.

### API REST

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/` | Vérifier l'état de l'API |
| GET | `/competences`, `/metiers` | Récupérer les référentiels |
| GET, POST | `/offres` | Lister ou créer des offres |
| PUT, DELETE | `/offres/{id_offre}` | Modifier ou supprimer une offre |
| GET, POST | `/candidats` | Lister ou créer des candidats |
| PUT, DELETE | `/candidats/{id_candidat}` | Modifier ou supprimer un candidat |
| GET | `/candidats/recherche?competences=...` | Rechercher des candidats par compétences |
| GET | `/candidats/metier?metier=...` | Rechercher des candidats par métier |
| GET | `/matching/{id_offre}` | Classer les candidats pour une offre |

Lors de la modification d'un candidat, le champ `metiers` est facultatif. Absent, les relations `EXERCE` existantes sont conservées. Fourni, seules les associations retirées sont supprimées. Une valeur vide n'efface jamais un score existant.

## 12. Tests et vérifications

### 12.1. Tests automatisés avec pytest

La suite `tests/` compte **85 tests**. Elle couvre :

- la configuration et les garde-fous ;
- la connexion à Neo4j ;
- la reconstruction du graphe depuis `data/graph_export.json` et son idempotence ;
- les contraintes d'unicité ;
- les opérations CRUD sur les candidats et les offres ;
- les relations `POSSEDE`, `REQUIERT`, `EXERCE` et `CONCERNE` ;
- les recherches par compétences et par métier ;
- le matching des 30 offres, avec un recalcul indépendant des scores et une comparaison du classement avec `tests/data/matching_reference.json`.

**Base de test**

Les tests utilisent uniquement une base Neo4j distincte de la production, décrite par trois variables :

- `TEST_NEO4J_URI`
- `TEST_NEO4J_USER`
- `TEST_NEO4J_PASSWORD`

Elles peuvent être définies dans l'environnement ou dans un fichier `.env.test`, ignoré par Git :

```bash
pip install -r requirements-dev.txt
cp .env.test.example .env.test
```

Renseignez les identifiants de la base de test dans `.env.test`, puis lancez :

```bash
python -m pytest
```

**Garde-fous de la suite**

- Les tests refusent de démarrer (code 3) si l'URI de test désigne la même base que `NEO4J_URI`, même écrite différemment.
- Ils vérifient aussi que les deux connexions ne mènent pas au même serveur Neo4j (`serverID`).
- L'application et les scripts sont redirigés vers la base de test avant d'être importés, et l'API vérifie qu'elle est bien connectée au serveur de test.
- La base de test doit être vide au premier lancement : elle est alors reconstruite depuis l'export. Une base qui contient d'autres données est refusée.
- Chaque test utilise des identifiants temporaires commençant par `ZZTEST_` et ne supprime que les données qu'il a créées.
- Le dernier test vérifie que la base est revenue exactement à l'état de l'export.

Sans configuration de test, seuls les tests de configuration s'exécutent. Les autres sont ignorés (`skipped`).

### 12.2. Vérifications manuelles

```bash
# Vérifier que l'API interroge bien Neo4j
curl http://127.0.0.1:8000/metiers

# Afficher le classement des candidats pour une offre
curl http://127.0.0.1:8000/matching/OFF001

# Lancer le matching dans le terminal
python scripts/matching_engine.py

# Comparer la base à l'export, en lecture seule
python scripts/rebuild_graph.py --cible bolt://localhost:7687 --verifier
```

L'API trie explicitement ses résultats :

- candidats et offres par identifiant ;
- compétences et métiers par nom ;
- matching par score décroissant, puis par identifiant de candidat.

Avec les mêmes données, les réponses sont donc identiques d'une exécution à l'autre.

## 13. Structure du projet

```text
matching-candidats-offre/
├── app/
│   ├── config.py                    Configuration Neo4j commune (.env)
│   └── main.py                      API FastAPI
├── scripts/
│   ├── generate_candidates.py       Génération des candidats
│   ├── import_candidates.py         Import des candidats
│   ├── generate_import_offers.py    Génération et import des offres
│   ├── matching_engine.py           Matching en console
│   ├── graph_model.py               Modèle du graphe : clés, relations, contraintes et empreinte
│   ├── export_graph.py              Export du graphe en JSON (lecture seule)
│   └── rebuild_graph.py             Reconstruction d'une base Neo4j
├── data/
│   ├── candidates.json              Données fictives des candidats
│   └── graph_export.json            Export complet du graphe (anonymisé)
├── tests/
│   ├── conftest.py                  Configuration des tests
│   ├── safety.py                    Garde-fous d'isolement
│   ├── data/
│   │   └── matching_reference.json  Classements de référence
│   └── test_*.py                    Tests automatisés
├── streamlit_app.py                 Interface web Streamlit
├── start.sh                         Démarrage des services
├── requirements.txt                 Dépendances Python
├── requirements-dev.txt             Dépendances de test
├── pytest.ini                       Configuration pytest
├── .env.example                     Modèle de configuration
├── .env.test.example                Modèle de configuration des tests
└── .gitignore                       Fichiers exclus de Git
```

---

**TalentMatch** associe Neo4j, FastAPI et Streamlit pour aider les recruteurs à analyser les profils et à repérer les candidats les plus adaptés à chaque offre.
