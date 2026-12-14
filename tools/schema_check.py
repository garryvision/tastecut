#!/usr/bin/env python3
"""Checks a JSON document against a JSON Schema, with the standard library only (the subset tastecut's contracts use).

Keywords: type (one or a list, with integer and null), const, enum, pattern (on strings), minimum, required,
properties, additionalProperties: false, items. Any other keyword is ignored.

    python3 -I tools/schema_check.py tools/schemas/lot-1.json review/lots/2026-12-15.json
"""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}

logger = logging.getLogger("schema_check")


def type_ok(value: object, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, TYPES[name])


def errors(value: object, schema: dict, path: str = "$") -> list[str]:
    """Every way the value breaks the schema, as « path : reason »; empty when it is valid."""
    found: list[str] = []
    names = schema.get("type")
    if names is not None and not any(type_ok(value, n) for n in ([names] if isinstance(names, str) else names)):
        return [f"{path} : type {type(value).__name__}, attendu {names}"]
    if "const" in schema and value != schema["const"]:
        found.append(f"{path} : {value!r} au lieu de {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path} : {value!r} hors de {schema['enum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        found.append(f"{path} : « {value} » ne suit pas {schema['pattern']}")
    if type_ok(value, "number") and "minimum" in schema and value < schema["minimum"]:
        found.append(f"{path} : {value} sous le minimum {schema['minimum']}")
    if isinstance(value, dict):
        found += [f"{path} : champ manquant « {k} »" for k in schema.get("required", []) if k not in value]
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            found += [f"{path} : champ inconnu « {k} »" for k in value if k not in props]
        for key, sub in props.items():
            if key in value:
                found += errors(value[key], sub, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += errors(item, schema["items"], f"{path}[{index}]")
    return found


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(argv) != 2:
        logger.error("usage : schema_check.py <schéma.json> <document.json>")
        return 2
    schema, document = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv)
    problems = errors(document, schema)
    for problem in problems:
        logger.error(problem)
    logger.info(f"{len(problems)} écart(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
