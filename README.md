# TalentMatch

Plateforme d'aide au recrutement qui met en correspondance des **candidats** et des
**offres d'emploi** à partir de leurs **compétences**, en s'appuyant sur une base de
données graphe Neo4j.

## 1. Objectif

Pour une offre donnée, TalentMatch classe tous les candidats selon leur degré de
correspondance avec les compétences requises (et leur niveau de maîtrise), puis
détaille pour chaque candidat les compétences satisfaites, à renforcer et absentes.
L'application permet aussi de gérer (CRUD) les candidats et les offres.

## 2. Architecture

```
Navigateur ──► Streamlit (streamlit_app.py, port 8501)
                   │  HTTP / JSON (requests)
                   ▼
               FastAPI (app/main.py, port 8000)
                   │  Bolt (pilote neo4j)
                   ▼
               Neo4j (ports 7474 HTTP / 7687 Bolt)
```

- `app/config.py` : configuration commune de la connexion Neo4j (lue dans `.env`).
- `app/main.py` : API REST (CRUD, recherches, matching).
- `streamlit_app.py` : interface web ; elle n'accède jamais directement à Neo4j.
- `scripts/` : scripts en ligne de commande (génération, import, matching en console).

## 3. Technologies

| Composant | Rôle | Versions validées |
|---|---|---|
| Python | Langage | 3.10 |
| FastAPI + Uvicorn | API REST | 0.115 → 0.162 / 0.30 → 0.54 |
| Pydantic | Validation des données | 2.7 → 2.14 |
| Streamlit | Interface web | 1.50 → 1.65 |
| Requests | Appels HTTP de l'interface vers l'API | 2.31 → 2.34 |
| Neo4j (pilote Python) | Accès à la base | 5.20 → 6.4 |
| python-dotenv | Chargement de `.env` | 1.0 → 1.2 |
| Neo4j (serveur) | Base de données graphe | 2026.10 |

## 4. Modèle de données Neo4j

**Nœuds**

| Label | Propriétés principales |
|---|---|
| `Candidat` | `idCandidat`, `nom`, `prenom`, `email`, `ville`, `anneesExperience`, `niveauEtude` |
| `Competence` | `nom` |
| `Offre` | `idOffre`, `titre`, `entreprise`, `ville`, `typeContrat`, `description` |
| `Metier` | `idMetier`, `nom` |

**Relations**

| Relation | Propriété | Signification |
|---|---|---|
| `(Candidat)-[:POSSEDE]->(Competence)` | `niveau` | Compétence du candidat et son niveau (`Débutant`, `Intermédiaire`, `Avancé`) |
| `(Offre)-[:REQUIERT]->(Competence)` | `niveauRequis` | Compétence exigée par l'offre et niveau requis |
| `(Candidat)-[:EXERCE]->(Metier)` | `score` | Métier(s) exercé(s) par le candidat |
| `(Offre)-[:CONCERNE]->(Metier)` | — | Métier auquel appartient l'offre (un par offre) |

Le métier de l'**offre** (`CONCERNE`) et les métiers **exercés par le candidat**
(`EXERCE`) sont deux informations distinctes et sont affichés séparément.

### Convention de `EXERCE.score`

Constat établi sur les données actuelles (219 relations, scores entiers de 1 à 4) :

- `score` = nombre de compétences du candidat qui sont requises par **au moins une
  offre** liée à ce métier (via `CONCERNE` puis `REQUIERT`) ;
- les relations `EXERCE` relient chaque candidat aux métiers pour lesquels ce score
  est **maximal** (ex æquo compris) — vérifié pour 99 candidats sur 100 ; le candidat
  `CAND100` n'a aucune relation `EXERCE`.

Ce score est **indépendant** du score de correspondance avec une offre : le matching
ne l'utilise pas.

Règles en vigueur :
- les 219 relations existantes et leurs scores sont conservés tels quels ; aucun
  script ne les recalcule (la reconstruction § 8 les recopie à l'identique) ;
- `CAND100` reste sans métier ;
- les formulaires permettent de saisir le score **manuellement** (entier facultatif),
  sans contrôler qu'il respecte la convention ci-dessus. Une modification qui ne
  transmet pas de score conserve le score existant.

**Amélioration future** (non réalisée) : proposer ou contrôler le score selon la
convention lors de la saisie, ou le calculer, après validation de la règle métier.

## 5. Fonctionnement du matching

Pour une offre, chaque compétence requise est comparée au niveau du candidat :

| Niveau du candidat \ requis | Débutant | Intermédiaire | Avancé |
|---|---|---|---|
| Absent | 0 | 0 | 0 |
| Débutant | 1 | 0,5 | 0,25 |
| Intermédiaire | 1 | 1 | 0,5 |
| Avancé | 1 | 1 | 1 |

**Score de correspondance** = moyenne des satisfactions sur les compétences requises
× 100, arrondie à 2 décimales. Les candidats sont classés par score décroissant ; à
score égal, par identifiant de candidat (classement déterministe).
Chaque compétence requise est rangée en : satisfaite (1), niveau insuffisant (entre 0
et 1, « à renforcer ») ou manquante (absente du profil).

Le même algorithme est utilisé par l'API (`GET /matching/{id_offre}`) et par le script
console `scripts/matching_engine.py`.

## 6. Installation

Prérequis : Ubuntu (ou WSL Ubuntu), Python 3.10+, Neo4j installé comme service
systemd (`neo4j`).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 7. Configuration (`.env`)

Les identifiants Neo4j ne sont **jamais** écrits dans le code. Ils sont lus dans les
variables d'environnement `NEO4J_URI`, `NEO4J_USER` et `NEO4J_PASSWORD`, chargées
depuis le fichier `.env` à la racine du projet par `app/config.py`.

```bash
cp .env.example .env
chmod 600 .env
# puis éditer .env et renseigner le vrai mot de passe
```

- Les variables déjà définies dans l'environnement du système sont **prioritaires**
  sur celles de `.env`.
- Si une variable manque, l'API, les scripts et `start.sh` s'arrêtent avec un message
  d'erreur explicite indiquant les variables manquantes.
- `.env` est ignoré par Git ; seul `.env.example` (valeurs fictives) est versionné.

## 8. Données : reconstruire une nouvelle base Neo4j

### 8.1 Méthode recommandée : export complet du graphe

`data/graph_export.json` contient **l'intégralité** du graphe de référence, avec toutes
les propriétés :

| Élément | Nombre | Identifiant |
|---|---|---|
| `Competence` (nom, catégorie, description) | 50 | `idCompetence` (`COMP001`…) |
| `Metier` (nom, domaine, description) | 10 | `idMetier` (`MET001`…) |
| `Candidat` | 100 | `idCandidat` |
| `Offre` (dont la description) | 30 | `idOffre` |
| `POSSEDE` (`niveau`) | 630 | — |
| `REQUIERT` (`niveauRequis`) | 142 | — |
| `EXERCE` (`score`, entier) | 219 | — |
| `CONCERNE` | 30 | — |

Le fichier contient aussi les comptes et une empreinte SHA-256 du contenu.
Reconstruire depuis cet export redonne **exactement** les données du fichier, donc
les mêmes scores et le même classement de matching. Les scripts d'import aléatoires
(§ 8.3) ne le permettent pas.

**Données anonymisées.** Toutes les données sont fictives. Dans la version publiée,
le candidat `CAND100` a été anonymisé : prénom « Candidat », nom « CAND100 »,
e-mail `cand100@example.com`, ville « Non renseignée » (voir `meta.anonymisation`).
Son identifiant, ses compétences, ses relations, ses scores `EXERCE` et ses
résultats de matching sont inchangés. Une base d'origine qui contiendrait d'autres
valeurs pour ces quatre propriétés sera donc signalée par `--verifier` comme
différente sur ce seul nœud.

**Étapes**

1. Installer Neo4j, démarrer une base **vide** et définir le mot de passe de
   l'utilisateur `neo4j`.
2. Configurer `.env` (§ 7) pour **cette** base.
3. Vérifier, puis reconstruire (depuis la racine du projet, environnement activé) :

   ```bash
   python scripts/rebuild_graph.py --cible bolt://localhost:7687 --verifier  # lecture seule : écarts éventuels
   python scripts/rebuild_graph.py --cible bolt://localhost:7687             # reconstruction
   ```

   `--cible` doit être **identique** à `NEO4J_URI` : c'est la confirmation explicite
   de la base qui sera écrite.

Le script :
- vérifie l'empreinte et la cohérence du fichier (identifiants uniques, extrémités des
  relations présentes) **avant** de se connecter ;
- crée les contraintes d'unicité (`IF NOT EXISTS`) : `Candidat.idCandidat`,
  `Offre.idOffre`, `Metier.idMetier`, `Competence.idCompetence`, `Competence.nom` ;
- importe nœuds et relations en **une seule transaction** avec `MERGE` sur les
  identifiants (tout ou rien, sans doublon) ;
- relit toute la base et la compare à l'export (nœuds, relations, propriétés,
  empreinte) ; il n'affiche « SUCCÈS » que si tout est identique.

Garde-fous :
- une base **déjà identique** à l'export n'est pas réécrite (réexécution sans effet) ;
- une base qui ne contient qu'une **partie identique** de l'export n'est complétée
  qu'avec `--reprendre` ;
- une base contenant **d'autres données ou des valeurs différentes** est refusée,
  sans aucune écriture.

**Mettre à jour l'export** depuis la base courante (lecture seule : transactions de
lecture, Neo4j y refuse toute écriture) :

```bash
python scripts/export_graph.py   # écrit data/graph_export.json
```

⚠️ Un nouvel export recopie les données **réelles** de la base, sans anonymisation.
Avant de le versionner, vérifier qu'il ne contient aucune information personnelle
(noms, e-mails, villes), et anonymiser au besoin.

### 8.2 Contraintes d'unicité d'une base existante

`rebuild_graph.py` crée les cinq contraintes sur une base neuve. Sur une base existante,
`--verifier` signale celles qui manquent (lecture seule). Avant de les ajouter, vérifier
qu'il n'y a ni doublon ni valeur absente :

```cypher
SHOW CONSTRAINTS;
MATCH (c:Competence) WITH c.idCompetence AS v, count(*) AS n WHERE n > 1 RETURN v, n;
MATCH (c:Competence) WITH c.nom AS v, count(*) AS n WHERE n > 1 RETURN v, n;
MATCH (c:Competence) WHERE c.idCompetence IS NULL OR c.nom IS NULL RETURN count(c);
```

### 8.3 Scripts de génération d'origine

> ⚠️ Ces scripts écrivent dans la base. Ne les lancez pas sur une base déjà remplie :
> ils utilisent des tirages aléatoires (niveaux de compétences, niveaux requis) et
> modifieraient les données et donc les résultats du matching.

Ils ne créent ni les nœuds `Competence` et `Metier` (qui doivent préexister) ni les
relations `EXERCE`. Ils restent fournis pour générer un **nouveau** jeu de données :

```bash
python scripts/generate_candidates.py      # (re)génère data/candidates.json — écrase le fichier existant
python scripts/import_candidates.py        # importe les candidats et leurs compétences (niveaux aléatoires)
python scripts/generate_import_offers.py   # génère et importe les offres (niveaux requis aléatoires)
```

Les données sont **fictives** : noms générés, adresses en `@example.com`.

## 9. Démarrage

```bash
./start.sh
```

Le script :
1. vérifie (et démarre si besoin) le service Neo4j, puis attend les ports 7474 et 7687 ;
2. vérifie la configuration `.env`, puis démarre FastAPI si le port 8000 est libre ;
3. démarre Streamlit si le port 8501 est libre ;
4. contrôle que chaque service répond, y compris que l'API interroge bien Neo4j.

Les services déjà démarrés sont réutilisés (pas de doublon). En cas d'échec, le script
affiche l'erreur et les dernières lignes du journal (`api.log`, `streamlit.log`) et
n'affiche jamais de message de succès.

Démarrage manuel équivalent :

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/bin/streamlit run streamlit_app.py --server.port 8501
```

## 10. URLs

| Interface | URL |
|---|---|
| Application Streamlit | http://localhost:8501 |
| API FastAPI | http://127.0.0.1:8000 |
| Documentation interactive de l'API (Swagger) | http://127.0.0.1:8000/docs |
| Neo4j Browser | http://localhost:7474 |

## 11. Fonctionnalités

**Matching des candidats** : sélection d'une offre (entreprise, ville, contrat, métier
de l'offre, description), analyse et classement des candidats, filtre par score
minimum, carte par candidat (ville, expérience, formation, métiers exercés, score de
correspondance) et profil détaillé (métiers exercés et score `EXERCE`, compétences
maîtrisées / à renforcer / absentes, comparaison compétence par compétence). Après
une première analyse, les résultats sont rechargés automatiquement lorsqu'une autre
offre est sélectionnée.

**Gestion des candidats** : consultation (filtres par nom, ville, niveau d'études ;
profil complet), ajout et modification (informations, compétences et niveaux,
métier(s) et score `EXERCE`), suppression avec confirmation, recherche avancée par
compétences (candidats possédant toutes les compétences choisies) et par métier.

**Gestion des offres** : consultation (détails et description complète du poste),
ajout et modification (métier, compétences requises et niveaux), suppression avec
confirmation.

**API REST**

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/` | État de l'API |
| GET | `/competences`, `/metiers` | Référentiels |
| GET / POST | `/offres` | Lister / créer des offres |
| PUT / DELETE | `/offres/{id_offre}` | Modifier / supprimer une offre |
| GET / POST | `/candidats` | Lister / créer des candidats |
| PUT / DELETE | `/candidats/{id_candidat}` | Modifier / supprimer un candidat |
| GET | `/candidats/recherche?competences=...` | Recherche par compétences |
| GET | `/candidats/metier?metier=...` | Recherche par métier |
| GET | `/matching/{id_offre}` | Classement des candidats pour une offre |

Lors d'une modification de candidat, le champ `metiers` est facultatif : absent, les
relations `EXERCE` existantes sont conservées ; fourni, seules les associations
retirées sont supprimées et un score existant n'est jamais effacé par une valeur vide.

## 12. Tests et vérifications

### 12.1 Tests automatisés (pytest)

La suite `tests/` (85 tests) couvre : configuration et garde-fous, connexion Neo4j,
reconstruction depuis `data/graph_export.json` et son idempotence, contraintes
d'unicité, CRUD des candidats et des offres, relations `POSSEDE`, `REQUIERT`,
`EXERCE` et `CONCERNE`, recherches par compétences et par métier, matching des
30 offres (scores recalculés indépendamment et classement comparé à
`tests/data/matching_reference.json`).

Les tests utilisent **uniquement une base Neo4j de test distincte**, décrite par
`TEST_NEO4J_URI`, `TEST_NEO4J_USER` et `TEST_NEO4J_PASSWORD` (environnement ou fichier
`.env.test`, ignoré par Git) :

```bash
pip install -r requirements-dev.txt
cp .env.test.example .env.test       # puis renseigner la base de TEST
python -m pytest
```

Garde-fous :
- les tests **refusent de démarrer** (code 3) si l'URI de test désigne la même base
  que `NEO4J_URI` (même hôte et même port, quelle que soit l'écriture), ou si les deux
  mènent au même serveur Neo4j (`serverID`) ;
- l'application et les scripts sont redirigés vers la base de test avant d'être
  importés, et l'API vérifie qu'elle est bien connectée au serveur de test ;
- la base de test doit être **vide** au premier lancement : elle est reconstruite
  depuis l'export ; une base contenant d'autres données est refusée ;
- chaque test crée ses données avec des identifiants temporaires `ZZTEST_…` et ne
  supprime que celles-ci ; le dernier test vérifie que la base est revenue
  exactement à l'export.

Sans configuration de test, seuls les tests de configuration s'exécutent ; les autres
sont ignorés (`skipped`).

### 12.2 Vérifications manuelles

```bash
curl http://127.0.0.1:8000/metiers           # l'API joint bien Neo4j
curl http://127.0.0.1:8000/matching/OFF001    # classement pour une offre
python scripts/matching_engine.py             # matching en console (lecture seule)
python scripts/rebuild_graph.py --cible bolt://localhost:7687 --verifier   # compare la base à l'export (lecture seule)
```

Les listes renvoyées par l'API sont triées explicitement : candidats et offres par
identifiant, compétences et métiers par nom, classement du matching par score
décroissant puis identifiant. Les réponses sont donc identiques d'une base à l'autre
pour les mêmes données.

## 13. Structure du projet

```
app/
  config.py                  configuration Neo4j commune (.env)
  main.py                    API FastAPI
scripts/
  generate_candidates.py     génération de data/candidates.json
  import_candidates.py       import des candidats
  generate_import_offers.py  génération et import des offres
  matching_engine.py         matching en console
  graph_model.py             description du graphe (clés, relations, contraintes, empreinte)
  export_graph.py            export du graphe en JSON (lecture seule)
  rebuild_graph.py           reconstruction d'une base depuis l'export
data/candidates.json         jeu de candidats fictif (entrée des scripts de génération)
data/graph_export.json       export complet du graphe de référence (anonymisé)
tests/                       tests automatisés (pytest, base de test isolée)
  conftest.py, safety.py     configuration de test et garde-fous
  data/matching_reference.json  classement validé des 30 offres
streamlit_app.py             interface web
start.sh                     démarrage des services
requirements.txt             dépendances Python
requirements-dev.txt         dépendances de test (pytest, httpx)
pytest.ini                   configuration pytest
.env.example                 modèle de configuration
.env.test.example            modèle de configuration de la base de test
```
