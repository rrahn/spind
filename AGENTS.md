## System shape

React SPA (`frontend/client`) is the only UI. Django (`backend/locker_tools/web`) is a headless JSON API: Django Ninja for the domain, django-allauth headless for accounts, PostgreSQL for storage. The browser calls Django **same-origin** through the Caddy edge: `/_allauth/browser/v1/*` and `/api/*`, forwarded unchanged; Django Ninja owns the `/api/v1` prefix. All other browser traffic goes to Webpack Dev Server in development. Decisions: `docs/adr/`; API, auth flow and commands: `docs/design/python-backend.md`.

## Delivery workflow

Work in **vertical slices**: each issue delivers one CRUD operation (create, read, update or delete) of one resource end-to-end: PostgreSQL model/migration → Django API with authz → React screen → tests at each layer. A slice is done when a guardian can perform it in the running app (`just up`) and the data is verifiably in PostgreSQL. Keep slices small enough for one focused PR; split by CRUD verb before splitting by layer.

Security-relevant slices follow `docs/adr/0002-parent-account-security.md`. Use synthetic `@example.invalid` data in tests and seeds.

## Testing

- `just check`: the contract for every change: ruff, mypy, ESLint, `tsc`, client tests and backend web tests. A change is done only when it passes; do not weaken a rule or exclude a file to make it pass without the maintainer's approval. Needs only Docker and uv.
- Python code is type-checked with mypy (django-stubs plugin). Annotate every parameter and return type in new or changed Python code; `just typecheck` runs mypy and `tsc`.
- `just test-db [pytest args]`: backend web tests on a throwaway PostgreSQL; needs only Docker and uv. Use real PostgreSQL for anything touching storage or concurrency.
- `just test-db-seed`: keeps that DB running with synthetic verified/unverified guardians for manual login checks.
- A git worktree shares the main checkout's `.env` through a symlink, which `just env` (and so `just up`) creates; never give a worktree its own `.env`, since a second `DJANGO_SECRET_KEY` makes the shared database's simulated lock codes unreadable. To run a worktree's stack beside another, export `COMPOSE_PROJECT_NAME`, `APP_PORT` and `MAIL_PORT` in the shell; email lands in Mailpit.

## Migrations before the first production release

Every database is disposable until the first production release: before going live, all migrations are replaced by a fresh `0001_initial` and every database is recreated. Until then, a migration holds only the schema change `makemigrations` generates, with no data handling and no migration tests. Bring development data in line by recreating the database and reseeding, and delete unused models, fields and states outright.

This is a temporary shortcut for development. The first production release ends it: from then on, real guardian data makes every migration matter, so data migrations and migration tests become mandatory. Replace this section as part of that release.

## Agent skills

### Issue tracker

Issues and specs for this repo live in GitHub Issues (`rrahn/spind`); use the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

This is a single-context repo: use a root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

### DB schema

Database layout, table relations or a migration's schema effect: `just db-schema` renders an interactive diagram. See `.agents/skills/db-schema/SKILL.md`.
