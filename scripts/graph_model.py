"""Description du graphe TalentMatch, partagée par l'export et la reconstruction.

Chaque type de nœud est identifié par une propriété clé unique ; chaque type
de relation relie un type de nœud source à un type de nœud cible. L'empreinte
SHA-256 est calculée sur une représentation canonique (triée) des données, ce
qui permet de vérifier qu'un export et une base contiennent exactement la même
chose.
"""

import hashlib
import json


EXPORT_FORMAT = "talentmatch-graph-export"
EXPORT_VERSION = 1

# Label -> propriété identifiante (unique, non nulle).
NODE_KEYS = {
    "Competence": "idCompetence",
    "Metier": "idMetier",
    "Candidat": "idCandidat",
    "Offre": "idOffre",
}

# Type de relation -> (label source, label cible).
RELATIONSHIPS = {
    "POSSEDE": ("Candidat", "Competence"),
    "REQUIERT": ("Offre", "Competence"),
    "EXERCE": ("Candidat", "Metier"),
    "CONCERNE": ("Offre", "Metier"),
}

# Contraintes d'unicité attendues : (nom, label, propriété).
# Competence.nom est aussi unique : l'API identifie les compétences par leur nom.
UNIQUENESS_CONSTRAINTS = [
    ("candidat_id_unique", "Candidat", "idCandidat"),
    ("offre_id_unique", "Offre", "idOffre"),
    ("metier_id_unique", "Metier", "idMetier"),
    ("competence_id_unique", "Competence", "idCompetence"),
    ("competence_nom_unique", "Competence", "nom"),
]


def canonical_data(nodes, relationships):

    """Return nodes/relationships sorted in a stable, comparable order."""

    return {
        "noeuds": {
            label: sorted(
                nodes.get(label, []),
                key=lambda props, key=NODE_KEYS[label]: props[key]
            )
            for label in NODE_KEYS
        },
        "relations": {
            rel_type: sorted(
                relationships.get(rel_type, []),
                key=lambda rel: (rel["de"], rel["vers"])
            )
            for rel_type in RELATIONSHIPS
        },
    }


def fingerprint(data):

    """SHA-256 of the canonical JSON form of {noeuds, relations}."""

    payload = json.dumps(
        canonical_data(data["noeuds"], data["relations"]),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def counts(data):

    return {
        "noeuds": {label: len(data["noeuds"].get(label, [])) for label in NODE_KEYS},
        "relations": {
            rel_type: len(data["relations"].get(rel_type, []))
            for rel_type in RELATIONSHIPS
        },
    }


def read_graph(tx):

    """Read the whole TalentMatch graph (to be used in a READ transaction).

    Raises ValueError if the graph contains elements the model does not
    describe (other labels, other relationship types, unexpected endpoints,
    missing keys, unsupported property types), so that an export can never
    be silently incomplete.
    """

    problems = []

    unknown_labels = tx.run("""
        MATCH (n)
        WITH labels(n) AS labels, count(*) AS c
        WHERE size(labels) <> 1 OR NOT labels[0] IN $known
        RETURN labels, c
    """, known=list(NODE_KEYS)).data()
    if unknown_labels:
        problems.append(f"nœuds hors modèle : {unknown_labels}")

    unknown_types = tx.run("""
        MATCH ()-[r]->()
        WITH type(r) AS t, count(*) AS c
        WHERE NOT t IN $known
        RETURN t, c
    """, known=list(RELATIONSHIPS)).data()
    if unknown_types:
        problems.append(f"relations hors modèle : {unknown_types}")

    nodes = {}
    for label, key in NODE_KEYS.items():
        rows = tx.run(
            f"MATCH (n:`{label}`) RETURN properties(n) AS p"
        ).data()
        nodes[label] = [row["p"] for row in rows]
        missing = sum(1 for row in rows if row["p"].get(key) is None)
        if missing:
            problems.append(f"{missing} nœud(s) {label} sans {key}")

    relationships = {}
    for rel_type, (source, target) in RELATIONSHIPS.items():
        source_key, target_key = NODE_KEYS[source], NODE_KEYS[target]
        wrong_ends = tx.run(f"""
            MATCH (a)-[r:`{rel_type}`]->(b)
            WHERE NOT (a:`{source}` AND b:`{target}`)
            RETURN count(r) AS c
        """).single()["c"]
        if wrong_ends:
            problems.append(
                f"{wrong_ends} relation(s) {rel_type} hors {source}->{target}"
            )
        rows = tx.run(f"""
            MATCH (a:`{source}`)-[r:`{rel_type}`]->(b:`{target}`)
            RETURN a.`{source_key}` AS de, b.`{target_key}` AS vers,
                   properties(r) AS proprietes
        """).data()
        relationships[rel_type] = rows

    for label, items in nodes.items():
        for props in items:
            for name, value in props.items():
                if not isinstance(value, (str, int, float, bool)):
                    problems.append(
                        f"{label}.{name} : type non pris en charge "
                        f"({type(value).__name__})"
                    )

    if problems:
        raise ValueError(
            "Le graphe ne correspond pas au modèle attendu : "
            + " ; ".join(problems)
        )

    return canonical_data(nodes, relationships)


def validate_export(data):

    """Check the internal consistency of an export; return a list of errors."""

    errors = []
    keys_by_label = {}

    for label, key in NODE_KEYS.items():
        values = [props.get(key) for props in data["noeuds"].get(label, [])]
        if any(value is None for value in values):
            errors.append(f"{label} : propriété {key} manquante")
        if len(values) != len(set(values)):
            errors.append(f"{label} : valeurs de {key} en double")
        keys_by_label[label] = set(values)

    for rel_type, (source, target) in RELATIONSHIPS.items():
        rels = data["relations"].get(rel_type, [])
        pairs = [(rel["de"], rel["vers"]) for rel in rels]
        if len(pairs) != len(set(pairs)):
            errors.append(f"{rel_type} : relations en double")
        orphans = [
            pair for pair in pairs
            if pair[0] not in keys_by_label[source]
            or pair[1] not in keys_by_label[target]
        ]
        if orphans:
            errors.append(
                f"{rel_type} : {len(orphans)} relation(s) vers des nœuds "
                f"absents de l'export (ex. {orphans[:3]})"
            )

    unknown = (
        set(data["noeuds"]) - set(NODE_KEYS)
    ) | (
        set(data["relations"]) - set(RELATIONSHIPS)
    )
    if unknown:
        errors.append(f"sections inconnues : {sorted(unknown)}")

    return errors
