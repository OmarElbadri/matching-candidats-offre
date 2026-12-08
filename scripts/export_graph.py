"""Export en lecture seule du graphe TalentMatch vers un fichier JSON.

Usage (depuis la racine du projet) :
    python scripts/export_graph.py [--sortie data/graph_export.json]

La base ciblée est celle de la configuration commune (NEO4J_URI, NEO4J_USER,
NEO4J_PASSWORD, voir app/config.py). Toutes les lectures sont faites dans des
transactions de LECTURE : Neo4j refuse toute écriture dans ce mode, le script
ne peut donc pas modifier la base.

L'export contient tous les nœuds (Competence, Metier, Candidat, Offre) avec
toutes leurs propriétés, toutes les relations (POSSEDE, REQUIERT, EXERCE,
CONCERNE) avec leurs propriétés, ainsi que des comptes et une empreinte
SHA-256 permettant de vérifier une reconstruction.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from neo4j import READ_ACCESS  # noqa: E402

from app.config import ConfigurationError, create_neo4j_driver  # noqa: E402
from graph_model import (  # noqa: E402
    EXPORT_FORMAT,
    EXPORT_VERSION,
    UNIQUENESS_CONSTRAINTS,
    counts,
    fingerprint,
    read_graph,
    validate_export,
)


# Informational server notifications (e.g. "label does not exist" on an
# empty database) are not useful here and would flood the output.
QUIET = "OFF"

DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "graph_export.json"


def main():

    parser = argparse.ArgumentParser(
        description="Exporte (en lecture seule) le graphe TalentMatch en JSON."
    )
    parser.add_argument(
        "--sortie",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"fichier JSON produit (défaut : {DEFAULT_OUTPUT.relative_to(PROJECT_ROOT)})",
    )
    args = parser.parse_args()

    try:
        driver = create_neo4j_driver()
    except ConfigurationError as erreur:
        sys.exit(f"Erreur de configuration : {erreur}")

    try:
        with driver.session(default_access_mode=READ_ACCESS, notifications_min_severity=QUIET) as session:
            data = session.execute_read(read_graph)
            server = session.execute_read(
                lambda tx: tx.run(
                    "CALL dbms.components() YIELD name, versions, edition "
                    "WHERE name = 'Neo4j Kernel' "
                    "RETURN versions[0] AS version, edition"
                ).single().data()
            )
    except ValueError as erreur:
        sys.exit(f"Export impossible : {erreur}")
    finally:
        driver.close()

    errors = validate_export(data)
    if errors:
        sys.exit("Export incohérent, fichier non écrit : " + " ; ".join(errors))

    export = {
        "meta": {
            "format": EXPORT_FORMAT,
            "version": EXPORT_VERSION,
            "exporte_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "neo4j": server,
            "contraintes_unicite": [
                {"nom": name, "label": label, "propriete": prop}
                for name, label, prop in UNIQUENESS_CONSTRAINTS
            ],
            "comptes": counts(data),
            "empreinte_sha256": fingerprint(data),
        },
        **data,
    }

    # Atomic write: a partial file never replaces a valid export.
    output = args.sortie.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(export, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, output)

    print(f"Export écrit : {output}")
    for section, values in export["meta"]["comptes"].items():
        print(f"  {section} : " + ", ".join(f"{k}={v}" for k, v in values.items()))
    print(f"  empreinte SHA-256 : {export['meta']['empreinte_sha256']}")


if __name__ == "__main__":
    main()
