# spind
Spind management application for schools

## Run locally

Install [just](https://github.com/casey/just) and Docker with Compose, and start
Docker. From this directory or the parent Locker workspace, run:

```sh
just up
```

This builds and starts the Caddy edge, Webpack Dev Server, Django API,
PostgreSQL and the Mailpit test inbox in the background, waits for readiness,
and serves the app at http://localhost:3000. Only Caddy is published as the web
entry point; Django and Webpack Dev Server have no published host ports. The
first run installs container dependencies and can take several minutes. A
missing project `.env` is copied from `.env.example`; edit it to configure the
optional simulator, then run `just up` again.

```sh
just status  # Show container health
just logs    # Follow logs (Ctrl-C stops following, not the containers)
just down    # Stop containers; database and dependency volumes are retained
```

Database storage is persistent. The database has no published host port, and
the app is bound to localhost. The
[development Compose file](frontend/docker-compose.dev.yml) is used locally and
in CI, not in production. Mailpit captures test mail at http://localhost:8025
and is not part of a production deployment. If startup fails, inspect the logs
with `just logs`. Do not delete volumes to resolve routine startup errors.

The parent-workspace `justfile` delegates to this project's tracked task runner.

The Django backend includes an opt-in
[RAS-inspired development simulator](docs/ras-simulator.md). It generates
synthetic codes only and is not compatible with real locks.

## Continuous integration

GitHub Actions runs on pull requests and pushes to `main`. It runs the backend
pytest suite (including the simulator) against a temporary PostgreSQL database,
the frontend client tests and build, and starts the Compose stack to smoke-test
API/account routing, CSRF, SPA deep links, assets, and the hot-reload WebSocket
through Caddy. The same smoke test fails on unapproved exposure: extra
published ports, extra Caddy upstreams, or a mismatch between Caddy routing and
Django's declared browser-facing and internal routes. It also checks that
Webpack and Caddy cannot connect directly to PostgreSQL or Mailpit's SMTP listener,
that Webpack cannot connect directly to Django, and that Django and the host
can still use Mailpit. The development inbox UI is intentionally not isolated
from containers by IP; it holds disposable local/CI test email only.
Browser signup tests are not yet automated.
