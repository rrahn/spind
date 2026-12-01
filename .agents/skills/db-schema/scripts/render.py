#!/usr/bin/env python3
"""Render introspect.sql JSON into a self-contained interactive HTML schema viewer.

Usage: psql ... -f introspect.sql | render.py [--title TITLE] [--out FILE]
Standard library only; the output works offline from file://.
"""
import argparse
import html
import json
import sys
from pathlib import Path

TEMPLATE = Path(__file__).with_name("viewer.html")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", nargs="?", help="schema JSON file (default: stdin)")
    parser.add_argument("--title", help="page title (default: database name)")
    parser.add_argument("--out", help="output HTML file (default: stdout)")
    args = parser.parse_args()

    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    try:
        schema = json.loads(raw)
    except json.JSONDecodeError as error:
        print(f"render.py: input is not schema JSON ({error}); did introspect.sql run?", file=sys.stderr)
        return 1
    if not isinstance(schema, dict) or not isinstance(schema.get("tables"), list):
        print("render.py: expected an object with a 'tables' list", file=sys.stderr)
        return 1
    schema["title"] = args.title or schema.get("database") or "Database schema"

    # Any "<" (e.g. "</script>" or "<!--" in a comment) can derail the HTML script parser;
    # \u003c is the same character to JSON.parse.
    data = json.dumps(schema, ensure_ascii=False).replace("<", "\\u003c")
    page = TEMPLATE.read_text().replace("__TITLE__", html.escape(schema["title"])).replace("__SCHEMA__", data)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(page)
        print(f"{args.out}: {len(schema['tables'])} tables", file=sys.stderr)
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
