---
name: db-schema
description: Interactive database schema diagram (tables, column types, FK relations, constraints, indexes) as a browser page. Use when the user wants to see the DB layout, an ER/class diagram, or how tables relate, or when reviewing a migration's effect on the schema.
---

# DB schema viewer

Generates `build/db-schema.html`: a single self-contained page (no network) drawn from the PostgreSQL catalog, so it shows what the migrations really produced, including partial unique indexes and check constraints that models alone hide.

## Steps

1. Pick the source:
   - `just db-schema`: this checkout's migrations applied to a throwaway Postgres (a per-run container `spind-schema-db-<pid>` on a free port, removed on exit, so parallel runs from several worktrees are safe). Needs only Docker and uv. Use it for "what does this branch's schema look like".
   - `just db-schema live`: the database of the running compose stack (`just up`), with whatever migrations it has applied. Use it to inspect a deployed/dev stack as-is.
2. Run it. Done when it prints `build/db-schema.html: <n> tables` and the `file://` URL (macOS also opens it). A migrate or psql error aborts with a non-zero exit; report it rather than rendering stale output.
3. Hand the user the `file://` URL. To check it yourself in the integrated browser, open that URL; the worktree is a trusted folder, `/tmp` is not.

## Reading the diagram

- Badges: `PK`, `FK`, `UQ` (unique), `U*` (unique only under a partial index's `WHERE`); `?` after the type means nullable.
- Edges are crow's-foot: the many end sits on the FK column, a bar pair means 1:1 (unique FK), a circle means the FK is nullable.
- Click a table for the side panel (all columns, references in/out, constraints, index definitions); click an FK row to jump to its target. `/` searches tables and columns, `F` fits, `Esc` clears.
- Django/allauth framework tables (`auth_*`, `django_*` and tables pointing at them) start hidden; toggle them in the group bar.
- Dragged positions persist per database in the browser's localStorage; **Auto-layout** resets them. **Copy Mermaid** yields an `erDiagram` for issues/PRs.

## Scripts

`scripts/` is project-agnostic and works for any PostgreSQL `public` schema:

- `introspect.sql`: catalog query emitting one JSON document (tables, columns, constraints, indexes). Run with `psql -XAtq -v ON_ERROR_STOP=1 -f introspect.sql`.
- `render.py [schema.json] [--title T] [--out FILE]`: stdlib-only; reads the JSON (file or stdin) into `viewer.html`.
- `viewer.html`: the template (vanilla JS + SVG). Edit it for viewer changes, then rerun the recipe.
