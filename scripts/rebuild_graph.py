"""Reconstruction d'une base Neo4j TalentMatch à partir d'un export JSON.

Usage (depuis la racine du projet, .env configuré pour la NOUVELLE base) :
    python scripts/rebuild_graph.py --cible bolt://hote:7687
    python scripts/rebuild_graph.py --cible bolt://hote:7687 --verifier

Options :
    --fichier    export à importer (défaut : data/graph_export.json)
    --cible      URI de la base à reconstruire ; doit être identique à
                 NEO4J_URI (confirmation explicite de la base visée)
    --verifier   compare seulement la base à l'export (lecture seule)
    --reprendre  autorise à compléter une base qui contient déjà une partie
                 (identique) de l'export

Garde-fous :
  * l'empreinte et la cohérence interne du fichier sont vérifiées avant
    toute connexion ;
  * la base n'est modifiée que si elle est vide, ou si elle ne contient
    qu'une partie identique de l'export et que --reprendre est fourni ;
  * une base contenant d'autres données, ou des valeurs différentes, est
    refusée sans aucune écriture ;
  * une base déjà identique à l'export n'est pas réécrite.

Import : contraintes d'unicité (IF NOT EXISTS), puis nœuds et relations en
une seule transaction avec MERGE sur les identifiants (réexécutable sans
doublon), puis vérification complète base <-> export.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from neo4j import READ_ACCESS, WRITE_ACCESS  # noqa: E402

from app.config import (  # noqa: E402
    ConfigurationError,
    create_neo4j_driver,
    get_neo4j_settings,
)
from graph_model import (  # noqa: E402
    EXPORT_FORMAT,
    EXPORT_VERSION,
    NODE_KEYS,
    RELATIONSHIPS,
    UNIQUENESS_CONSTRAINTS,
    canonical_data,
    counts,
    fingerprint,
    read_graph,
    validate_export,
)


# Informational server notifications (e.g. "label does not exist" on an
# empty database) are not useful here and would flood the output.
QUIET = "OFF"

DEFAULT_INPUT = PROJECT_ROOT / "data" / "graph_export.json"


def fail(message):

    sys.exit(f"ARRÊT (aucune écriture effectuée) : {message}")


def load_export(path):

    try:
        with open(path, encoding="utf-8") as handle:
            export = json.load(handle)
    except (OSError, json.JSONDecodeError) as erreur:
        fail(f"lecture de {path} impossible : {erreur}")

    meta = export.get("meta", {})
    if meta.get("format") != EXPORT_FORMAT or meta.get("version") != EXPORT_VERSION:
        fail(f"{path} n'est pas un export {EXPORT_FORMAT} v{EXPORT_VERSION}.")

    data = canonical_data(export.get("noeuds", {}), export.get("relations", {}))
    errors = validate_export(
        {"noeuds": export.get("noeuds", {}), "relations": export.get("relations", {})}
    )
    if errors:
        fail("export incohérent : " + " ; ".join(errors))
    if fingerprint(data) != meta.get("empreinte_sha256"):
        fail("l'empreinte SHA-256 ne correspond pas : fichier modifié ou corrompu.")
    if counts(data) != meta.get("comptes"):
        fail("les comptes du fichier ne correspondent pas à son contenu.")

    return data, meta


def index_graph(data):

    """{(label, key): props} and {(type, from, to): props} for comparisons."""

    nodes = {
        (label, props[NODE_KEYS[label]]): props
        for label, items in data["noeuds"].items()
        for props in items
    }
    rels = {
        (rel_type, rel["de"], rel["vers"]): rel["proprietes"]
        for rel_type, items in data["relations"].items()
        for rel in items
    }
    return nodes, rels


def compare(database, export):

    """Return (missing, different, extra) element descriptions."""

    db_nodes, db_rels = index_graph(database)
    ex_nodes, ex_rels = index_graph(export)
    missing, different, extra = [], [], []

    for db_items, ex_items in ((db_nodes, ex_nodes), (db_rels, ex_rels)):
        for ident, props in ex_items.items():
            if ident not in db_items:
                missing.append(ident)
            elif db_items[ident] != props:
                different.append(ident)
        extra.extend(ident for ident in db_items if ident not in ex_items)

    return missing, different, extra


def check_constraints(session):

    existing = session.execute_read(
        lambda tx: tx.run(
            "SHOW CONSTRAINTS YIELD type, labelsOrTypes, properties "
            "WHERE type IN ['UNIQUENESS', 'NODE_PROPERTY_UNIQUENESS'] "
            "RETURN labelsOrTypes, properties"
        ).data()
    )
    present = {
        (row["labelsOrTypes"][0], row["properties"][0])
        for row in existing
        if len(row["labelsOrTypes"]) == 1 and len(row["properties"]) == 1
    }
    return [
        (name, label, prop)
        for name, label, prop in UNIQUENESS_CONSTRAINTS
        if (label, prop) not in present
    ]


def create_constraints(session):

    for name, label, prop in UNIQUENESS_CONSTRAINTS:
        # Schema commands must run in their own transaction.
        session.run(
            f"CREATE CONSTRAINT `{name}` IF NOT EXISTS "
            f"FOR (n:`{label}`) REQUIRE n.`{prop}` IS UNIQUE"
        ).consume()


def import_data(tx, data):

    for label, key in NODE_KEYS.items():
        rows = [
            {"cle": props[key], "proprietes": props}
            for props in data["noeuds"][label]
        ]
        written = tx.run(f"""
            UNWIND $rows AS row
            MERGE (n:`{label}` {{`{key}`: row.cle}})
            SET n = row.proprietes
            RETURN count(n) AS c
        """, rows=rows).single()["c"]
        if written != len(rows):
            raise RuntimeError(f"{label} : {written}/{len(rows)} nœuds écrits")

    for rel_type, (source, target) in RELATIONSHIPS.items():
        rows = data["relations"][rel_type]
        written = tx.run(f"""
            UNWIND $rows AS row
            MATCH (a:`{source}` {{`{NODE_KEYS[source]}`: row.de}})
            MATCH (b:`{target}` {{`{NODE_KEYS[target]}`: row.vers}})
            MERGE (a)-[r:`{rel_type}`]->(b)
            SET r = row.proprietes
            RETURN count(r) AS c
        """, rows=rows).single()["c"]
        if written != len(rows):
            # Raising inside the transaction function rolls everything back.
            raise RuntimeError(
                f"{rel_type} : {written}/{len(rows)} relations écrites "
                "(extrémité introuvable)"
            )


def print_summary(title, data):

    print(title)
    for section, values in counts(data).items():
        print(f"  {section} : " + ", ".join(f"{k}={v}" for k, v in values.items()))
    print(f"  empreinte SHA-256 : {fingerprint(data)}")


def main():

    parser = argparse.ArgumentParser(
        description="Reconstruit une base Neo4j TalentMatch depuis un export JSON."
    )
    parser.add_argument("--fichier", type=Path, default=DEFAULT_INPUT)
    parser.add_argument(
        "--cible",
        required=True,
        help="URI de la base visée ; doit être identique à NEO4J_URI",
    )
    parser.add_argument(
        "--verifier",
        action="store_true",
        help="compare la base à l'export sans rien écrire",
    )
    parser.add_argument(
        "--reprendre",
        action="store_true",
        help="complète une base contenant déjà une partie identique de l'export",
    )
    args = parser.parse_args()

    export, meta = load_export(args.fichier)
    print_summary(f"Export : {args.fichier} (du {meta.get('exporte_le')})", export)

    try:
        uri, _, _ = get_neo4j_settings()
    except ConfigurationError as erreur:
        fail(f"configuration : {erreur}")
    if args.cible.strip() != uri:
        fail(
            f"--cible ({args.cible}) ne correspond pas à NEO4J_URI ({uri}). "
            "Configurez NEO4J_URI pour la base à reconstruire et confirmez-la "
            "avec --cible."
        )

    driver = create_neo4j_driver()
    try:
        with driver.session(default_access_mode=READ_ACCESS, notifications_min_severity=QUIET) as session:
            try:
                database = session.execute_read(read_graph)
            except ValueError as erreur:
                fail(f"base cible : {erreur}")

        missing, different, extra = compare(database, export)
        is_empty = not any(counts(database)["noeuds"].values())
        print_summary(f"Base cible : {uri}", database)

        if args.verifier:
            if missing or different or extra:
                print(
                    f"DIFFÉRENCES : {len(missing)} manquant(s), "
                    f"{len(different)} différent(s), {len(extra)} en trop."
                )
                for label, items in (
                    ("manquants", missing),
                    ("différents", different),
                    ("en trop", extra),
                ):
                    if items:
                        print(f"  {label} (extrait) : {items[:5]}")
                sys.exit(1)
            print("IDENTIQUE : la base correspond exactement à l'export.")
            with driver.session(default_access_mode=READ_ACCESS, notifications_min_severity=QUIET) as session:
                absent = check_constraints(session)
            if absent:
                print(f"Contraintes d'unicité absentes : {absent}")
            return

        if different or extra:
            fail(
                f"la base cible contient des données absentes de l'export "
                f"({len(extra)}) ou différentes ({len(different)}), par ex. "
                f"{(different + extra)[:5]}. Utilisez une base vide."
            )
        if not missing:
            print("Base déjà identique à l'export : aucune écriture nécessaire.")
            with driver.session(default_access_mode=READ_ACCESS, notifications_min_severity=QUIET) as session:
                absent = check_constraints(session)
            if absent:
                print(f"Attention : contraintes d'unicité absentes : {absent}")
            return
        if not is_empty and not args.reprendre:
            fail(
                "la base cible n'est pas vide (elle contient une partie de "
                "l'export). Relancez avec --reprendre pour la compléter."
            )

        with driver.session(default_access_mode=WRITE_ACCESS, notifications_min_severity=QUIET) as session:
            create_constraints(session)
            absent = check_constraints(session)
            if absent:
                fail(
                    "contraintes d'unicité non créées (un nom est peut-être "
                    f"déjà utilisé par une autre contrainte) : {absent}"
                )
            session.execute_write(import_data, export)
            rebuilt = session.execute_read(read_graph)

        missing, different, extra = compare(rebuilt, export)
        print_summary("Base reconstruite :", rebuilt)
        if missing or different or extra or fingerprint(rebuilt) != fingerprint(export):
            sys.exit(
                "ÉCHEC DE VÉRIFICATION : la base reconstruite diffère de l'export "
                f"({len(missing)} manquant(s), {len(different)} différent(s), "
                f"{len(extra)} en trop)."
            )
        print(
            "SUCCÈS : base reconstruite et vérifiée (nœuds, relations, "
            "propriétés, empreinte, contraintes d'unicité)."
        )
    finally:
        driver.close()


if __name__ == "__main__":
    main()
