#!/usr/bin/env python3
"""Lit ou modifie les valeurs « GitOps » des fichiers values-*.yaml, sans toucher au reste.

Seules les lignes marquées par un commentaire « # gitops:<clé> » sont modifiables : la CI/CD
ne peut donc changer que ce qui est prévu (tags d'image, canary, promotion), et les
commentaires du fichier sont conservés (contrairement à un yaml.dump).

    python scripts/gitops_set.py helm/fraud-sms/values-staging.yaml staging.api.tag=1.1.0-abc1234
    python scripts/gitops_set.py helm/fraud-sms/values-production.yaml --get production.canary.weight
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

LINE = re.compile(r"^(?P<prefix>\s*[\w.-]+:\s*)(?P<value>.*?)(?P<suffix>\s+#\s*gitops:(?P<key>[\w.-]+)\s*)$")


def format_value(raw: str) -> str:
    if raw.lower() in {"true", "false"}:
        return raw.lower()
    if re.fullmatch(r"-?\d+", raw):
        return raw
    return '"' + raw.replace("\\", "\\\\").replace('"', '\\"') + '"'


def parse_value(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


def get_values(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        m = LINE.match(line)
        if m:
            values[m["key"]] = parse_value(m["value"])
    return values


def set_values(path: Path, updates: dict[str, str]) -> list[str]:
    lines = path.read_text().splitlines(keepends=True)
    found, changed = set(), []
    for i, line in enumerate(lines):
        ending = "\n" if line.endswith("\n") else ""
        m = LINE.match(line.rstrip("\n"))
        if m and m["key"] in updates:
            found.add(m["key"])
            new = format_value(updates[m["key"]])
            if m["value"].strip() != new:
                lines[i] = f"{m['prefix']}{new}{m['suffix']}{ending}"
                changed.append(f"{m['key']}: {m['value'].strip()} -> {new}")
    missing = set(updates) - found
    if missing:
        raise KeyError(f"marqueur(s) gitops introuvable(s) dans {path} : {', '.join(sorted(missing))}")
    path.write_text("".join(lines))
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("assignments", nargs="*", help="clé=valeur")
    parser.add_argument("--get", help="affiche la valeur d'une clé")
    args = parser.parse_args(argv)

    if args.get:
        values = get_values(args.file)
        if args.get not in values:
            print(f"clé inconnue : {args.get}", file=sys.stderr)
            return 1
        print(values[args.get])
        return 0

    updates = {}
    for item in args.assignments:
        key, sep, value = item.partition("=")
        if not sep:
            parser.error(f"attendu clé=valeur, reçu {item!r}")
        updates[key] = value
    try:
        changed = set_values(args.file, updates)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 1
    for c in changed or ["aucun changement"]:
        print(f"{args.file}: {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
