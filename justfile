# Spind monorepo task runner.
# Wraps the existing backend (uv) and frontend (yarn) commands so every
# workflow runs via `just`.

set shell := ["bash", "-cu"]

# Load variables from .env (git-ignored) when present.
set dotenv-load := true

backend_dir := "backend"
frontend_dir := "frontend"
dev_compose := frontend_dir + "/docker-compose.dev.yml"

# List available recipes.
default:
    @just --list

# Create a local .env from the template if it does not exist.
env:
    python3 {{backend_dir}}/locker_tools/local_env.py

# Install backend and frontend dependencies.
install:
    cd {{backend_dir}} && uv sync
    cd {{frontend_dir}} && yarn install

# Run the frontend dev server (and Storybook).
dev:
    cd {{frontend_dir}} && yarn dev

# Build the frontend for production.
build:
    cd {{frontend_dir}} && yarn build

# Run the full Python suite against the Compose PostgreSQL database.
test:
    docker compose --env-file .env -f {{dev_compose}} exec -T backend uv run --no-sync pytest

# Run the existing importer/assignment tests without a database.
test-tools:
    cd {{backend_dir}} && uv run pytest --ignore=tests/web

# The contract every change must fulfil: lint, type-check and all tests pass. Needs only Docker and uv.
# Frontend (one container) and backend run in parallel; output lines are prefixed with their side.
check:
    #!/usr/bin/env bash
    set -uo pipefail
    just _frontend "yarn lint && yarn typecheck && yarn test:client" 2>&1 | sed -u 's/^/[frontend] /' &
    frontend=$!
    { (cd {{backend_dir}} && uv run ruff check . && uv run mypy && uv run mypy --config-file mypy-strict.ini locker_tools/web/booking/class_systems locker_tools/web/booking/services.py locker_tools/web/booking/payments locker_tools/web/booking/code_system.py locker_tools/web/booking/code_provisioning.py locker_tools/web/ras_code_system.py) && just test-db; } 2>&1 | sed -u 's/^/[backend] /'
    backend=$?
    wait "$frontend"; frontend=$?
    [[ $frontend -eq 0 ]] || echo "check: frontend FAILED (eslint, tsc or client tests; see [frontend] lines)" >&2
    [[ $backend -eq 0 ]] || echo "check: backend FAILED (ruff, mypy or test-db; see [backend] lines)" >&2
    [[ $frontend -eq 0 && $backend -eq 0 ]] && echo "check: all passed"

# Lint the backend (pinned ruff) and the frontend (eslint).
lint:
    cd {{backend_dir}} && uv run ruff check .
    just _frontend "yarn lint"

# Type-check the backend (mypy) and the frontend, including their tests.
typecheck:
    cd {{backend_dir}} && uv run mypy
    cd {{backend_dir}} && uv run mypy --config-file mypy-strict.ini locker_tools/web/booking/class_systems locker_tools/web/booking/services.py locker_tools/web/booking/payments locker_tools/web/booking/code_system.py locker_tools/web/booking/code_provisioning.py locker_tools/web/ras_code_system.py
    just _frontend "yarn typecheck"

# Run the frontend API client tests.
test-client:
    just _frontend "yarn test:client"

# Run a yarn command in the frontend image with isolated dependencies.
# node_modules lives in a named volume per checkout and image, so `yarn install` is a quick no-op while yarn.lock is unchanged.
_frontend command:
    #!/usr/bin/env bash
    set -euo pipefail
    image=$(docker build -q -t spind-frontend-tools {{frontend_dir}})
    image=${image#sha256:}
    volume="spind-frontend-node-modules-{{sha256(justfile_directory())}}"
    volume="${volume:0:40}-${image:0:12}"
    docker run --rm -v "{{justfile_directory()}}/{{frontend_dir}}:/app" -v "$volume:/app/node_modules" \
        -v spind-frontend-tools-yarn-cache:/root/.yarn -e YARN_INSTALL_STATE_PATH=/app/node_modules/.yarn-state.gz -w /app spind-frontend-tools \
        sh -c 'yarn install --immutable >/dev/null && {{command}}'

# Start the local stack via docker compose (see .env.example for side-by-side worktree ports).
up: env
    env -u DJANGO_SECRET_KEY docker compose --env-file .env -f {{dev_compose}} up --build --wait --wait-timeout 600
    @echo "Locker app: http://localhost:${APP_PORT:-3000} (parent signup: /registrieren)"
    @echo "Python API docs (through Caddy): http://localhost:${APP_PORT:-3000}/api/v1/docs"
    @echo "Local email inbox: http://localhost:${MAIL_PORT:-8025}"

# Smoke-test the development edge after `just up`.
smoke-edge:
    cd {{frontend_dir}} && env -u DJANGO_SECRET_KEY COMPOSE_ENV_FILE="{{justfile_directory()}}/.env" python3 caddy/smoke_test.py

# Test guardian authentication in Chromium against a disposable Caddy stack.
smoke-browser:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{frontend_dir}}"
    export COMPOSE_PROJECT_NAME="spind-browser-$$"
    export APP_PORT=3100 MAIL_PORT=8125
    export DJANGO_DEBUG=true DJANGO_SECRET_KEY=local-browser-test-key
    export POSTGRES_PASSWORD=local-browser-test-password CODE_SIMULATOR_ENABLED=false
    compose() { docker compose --env-file /dev/null -f docker-compose.dev.yml "$@"; }
    trap 'compose down --volumes --rmi local' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    compose up --build --wait --wait-timeout 600
    yarn test:browser

# Stop the local stack.
down:
    docker compose -f {{dev_compose}} down

# Follow application and database logs.
logs:
    docker compose -f {{dev_compose}} logs --follow

# Show container health and published ports.
status:
    docker compose -f {{dev_compose}} ps

test-pg:
    docker compose --env-file .env -f {{dev_compose}} exec -T backend uv run --no-sync pytest tests/web

# Throwaway PostgreSQL for tests: RAM-backed (tmpfs), separate port, no compose stack needed.
test_db_container := "spind-test-db"
test_db_port := env_var_or_default("TEST_DB_PORT", "55432")
test_db_env := "POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=" + test_db_port + " POSTGRES_USER=locker POSTGRES_DB=lockerdb POSTGRES_PASSWORD=test-only"
# Production settings (real Argon2id hashing) with a throwaway secret, debug-only.
test_db_django := "DJANGO_SETTINGS_MODULE=locker_tools.web.settings DJANGO_SECRET_KEY=test-db-only DJANGO_DEBUG=true"

# Start the throwaway test database (idempotent).
test-db-up:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! docker container inspect {{test_db_container}} >/dev/null 2>&1; then
        docker run -d --rm --name {{test_db_container}} --tmpfs /var/lib/postgresql/data \
            -e POSTGRES_USER=locker -e POSTGRES_PASSWORD=test-only -e POSTGRES_DB=lockerdb \
            -p 127.0.0.1:{{test_db_port}}:5432 postgres:17-alpine >/dev/null
    fi
    # TCP readiness: the image's init server listens on the unix socket only.
    until docker exec {{test_db_container}} pg_isready -h 127.0.0.1 -U locker -d lockerdb >/dev/null 2>&1; do sleep 0.5; done
    echo "Test database ready on 127.0.0.1:{{test_db_port}}"

# Stop and discard the throwaway test database.
test-db-down:
    docker stop {{test_db_container}} >/dev/null 2>&1 || true

# Run the PostgreSQL-backed tests on a fresh throwaway database; extra args go to pytest.
test-db *args: test-db-down test-db-up
    #!/usr/bin/env bash
    set -euo pipefail
    trap 'just test-db-down' EXIT
    cd {{backend_dir}} && env {{test_db_env}} uv run pytest tests/web {{args}}

# Migrate the running test database and seed synthetic login scenarios for manual exploration.
test-db-seed: test-db-up
    cd {{backend_dir}} && env {{test_db_env}} {{test_db_django}} uv run locker-web migrate --noinput
    cd {{backend_dir}} && env {{test_db_env}} {{test_db_django}} uv run locker-web seed_dashboard_scenarios

# Seed synthetic guardians, a demo school with a released school year and a sample family into the running stack.
# `just seed --ras-test-locks` also assigns three booked lockers to the RAS test locks (needs RAS_API_KEY).
seed *args:
    docker compose --env-file .env -f {{dev_compose}} exec -T backend uv run --no-sync locker-web seed_dashboard_scenarios {{args}}

# Interactive DB schema diagram -> build/db-schema.html (source: branch = this checkout's migrations, live = running stack).
db-schema source="branch":
    #!/usr/bin/env bash
    set -euo pipefail
    scripts=.agents/skills/db-schema/scripts
    psql_json='psql -XAtq -v ON_ERROR_STOP=1'
    case "{{source}}" in
      branch)
        # Per-run container on a free host port, so parallel runs (other worktrees) never collide.
        name="spind-schema-db-$$"
        trap 'docker stop "$name" >/dev/null 2>&1 || true' EXIT
        docker run -d --rm --name "$name" --tmpfs /var/lib/postgresql/data \
            -e POSTGRES_USER=locker -e POSTGRES_PASSWORD=test-only -e POSTGRES_DB=lockerdb \
            -p 127.0.0.1::5432 postgres:17-alpine >/dev/null
        port=$(docker port "$name" 5432/tcp | head -n1 | sed 's/.*://')
        until docker exec "$name" pg_isready -h 127.0.0.1 -U locker -d lockerdb >/dev/null 2>&1; do sleep 0.5; done
        (cd {{backend_dir}} && env POSTGRES_HOST=127.0.0.1 POSTGRES_PORT="$port" POSTGRES_USER=locker POSTGRES_DB=lockerdb POSTGRES_PASSWORD=test-only {{test_db_django}} uv run locker-web migrate --noinput >/dev/null)
        json=$(docker exec -i "$name" $psql_json -U locker -d lockerdb < "$scripts/introspect.sql")
        title="spind schema ($(git rev-parse --abbrev-ref HEAD))" ;;
      live)
        json=$(docker compose --env-file .env -f {{dev_compose}} exec -T postgres \
            sh -c "$psql_json -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\"" < "$scripts/introspect.sql")
        title="spind schema (live stack)" ;;
      *) echo "usage: just db-schema [branch|live]" >&2; exit 2 ;;
    esac
    python3 "$scripts/render.py" --title "$title" --out build/db-schema.html <<< "$json"
    echo "file://$PWD/build/db-schema.html"
    if [[ "$(uname)" == Darwin ]]; then open build/db-schema.html; fi

api-test:
    just test-pg

migrate:
    docker compose --env-file .env -f {{dev_compose}} exec -T backend uv run --no-sync locker-web migrate --noinput

createsuperuser:
    docker compose --env-file .env -f {{dev_compose}} exec backend uv run --no-sync locker-web createsuperuser

deploy:
    @echo "not yet - production deployment (E13, #36)"
