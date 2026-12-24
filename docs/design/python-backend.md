# Python booking backend: first implementation slice

Stack: Django 5.2, Django ORM/migrations, Django Ninja, django-allauth and
PostgreSQL. This is an additive backend in the existing Python package, not a
replacement React application. See the [decision](../adr/0001-django-postgresql-backend.md).

## Tables and relationships

All domain rows and guardian accounts have generated UUID primary keys.
Each model lives in its own module under
[`booking/models/`](../../backend/locker_tools/web/booking/models/).
The package's `__init__.py` re-exports the public models, so callers continue to
use `from locker_tools.web.booking.models import Locker, Pupil` without knowing
the individual module layout. Model modules import their dependencies directly.
Foreign keys use protective deletion: accidental deletion cannot cascade through
pupil, payment or booking history. A future retention workflow must explicitly
anonymise or remove records in the appropriate order.

| Table/model | Purpose and relationships | Important uniqueness |
|---|---|---|
| User | Guardian/staff identity; Django password hash; allauth email verification and sessions | Email, including case-insensitive comparison |
| School | Inventory and class-system boundary; not the contracting operator | Slug |
| SchoolYear | School, named rental period, access dates, booking start, booking switch and price in cents | School + label |
| Floor | School, level, display name, optional local image path | School + level |
| Classroom | Floor, room label and optional normalized floor-plan anchor | Floor + label |
| ClassGroup | School year, named class and classroom | School year + class label |
| LockerUnit | Floor, cabinet number, normalized floor-plan anchor and dimensions | Floor + cabinet number |
| Locker | Individually bookable compartment; unit, compartment number, serviceability, optional code system and lock reference | Unit + compartment; non-empty lock reference |
| Pupil | Owning guardian, school, given and family names, current class (unknown when empty) | No name-based deduplication |
| LockerCodeChangeStatus | Locker, how its latest code change went (`pending`, `ready`, `error`) and a staff-only error message; never the code | Locker |
| LockerSlot | Locker's allocation identity for one school year | Locker + school year |
| Hold | Pupil, school year, class label at selection time, slot, expiry and independent hold status | One active hold per slot and per pupil and school year |
| Booking | Pupil, school year, class label copied from the hold, slot, originating hold, amount/currency and booking status | One confirmed booking per slot and per pupil and school year; originating hold |
| PaymentAttempt | Hold, provider, provider checkout id and URL, amount/currency and payment outcome | Non-null provider reference; one open (`created`, `pending`, `unknown`) attempt per hold |
| SupportTicket | Booking, opening user, message and support state | None |

```mermaid
erDiagram
    User ||--o{ Pupil : owns
    School ||--o{ SchoolYear : defines
    School ||--o{ Floor : contains
    Floor ||--o{ Classroom : contains
    Floor ||--o{ LockerUnit : contains
    LockerUnit ||--o{ Locker : contains
    SchoolYear ||--o{ ClassGroup : defines
    Classroom ||--o{ ClassGroup : houses
    Pupil }o--o| ClassGroup : current_class
    Locker ||--o{ LockerSlot : allocates
    Locker ||--o| LockerCodeChangeStatus : tracks
    SchoolYear ||--o{ LockerSlot : applies
    Pupil ||--o{ Hold : requests
    SchoolYear ||--o{ Hold : applies
    LockerSlot ||--o{ Hold : protects
    Hold ||--o{ PaymentAttempt : pays
    Hold ||--o| Booking : originates
    Pupil ||--o{ Booking : uses
    SchoolYear ||--o{ Booking : applies
    LockerSlot ||--o{ Booking : grants
    Booking ||--o{ SupportTicket : reports
    User ||--o{ SupportTicket : opens
```

Database constraints enforce identity/claim uniqueness, non-negative money and
ordered dates. API operations check cross-school references and ownership;
foreign keys alone cannot ensure these cross-table conditions. Do not introduce
direct ORM writes, generic admin editing or import shortcuts that bypass those
rules. Booking/payment/credential tables are schema scaffolding, not a completed
fulfillment workflow, and are intentionally not editable through generic admin.

## Locker code systems

The [`CodeSystem` protocol](../../backend/locker_tools/web/booking/code_system.py)
is the seam for locker-code adapters. Each operation takes the lock reference in
that system. `current_code` reads without changing the lock; `new_code`
invalidates the current code and returns its replacement. Both return
`AccessCode`, sensitive text that preserves leading zeroes.

`LockUnknown` is permanent for the given reference. `CodeSystemUnavailable`
means the operation is safe to retry. `OutcomeUnknown` applies only to
replacement: read and reconcile the lock state before attempting another one.

The in-process simulator requires explicit provisioning of each simulated lock.
It uses four-digit codes and stores them encrypted in its own PostgreSQL table.
Repeated provisioning leaves the current code unchanged. Tests install the
simulator app; development can opt in with `CODE_SIMULATOR_ENABLED=true`.
Non-debug deployments do not install it and reject attempts to enable it.
Neither booking nor an HTTP route calls this adapter yet.
The legacy HTTP simulator has been removed. Existing development databases
may still have its unused table until they are recreated.

Staff can assign a `code_system` registry key and a `lock_ref` when adding a
locker. Both are omitted from guardian inventory. Lockers without a code system
remain unassigned. Django explicitly registers adapter instances at startup.
The class name is the persisted key (for example, `SimulatorCodeSystem`);
renaming a registered class requires updating its locker assignments.
The simulator derives its encryption key from Django's `SECRET_KEY`; reset the
simulator data if that secret changes. The container runs
`locker-web check_code_systems` after migrating and before serving to reject
stored assignments to adapters that were not registered.

`RasCodeSystem` connects to the Euro-Locks
[RASLock API](https://remote-locking.com/api/documentation). It is registered only
when `RAS_API_KEY` is set; `RAS_BASE_URL` defaults to
`https://remote-locking.com/api`. Its `lock_ref` is the numeric RAS lock id.
`current_code` reads `current_access_code` from `GET /lock/{id}`. `new_code` sends
exactly one `POST /lock/advancecodes?lock_id={id}` and returns the new current code.
RAS answers `422` for unknown locks and locks owned by another account; the
adapter raises `LockUnknown`. Failed reads, rejected requests (such as `401` or
`429`) and replacements that could not connect are `CodeSystemUnavailable`.
A replacement that may have reached RAS without a readable success, such as a
read timeout or `5xx`, is `OutcomeUnknown`. The adapter never logs codes, the
master code or the API key. Adapter tests use synthetic responses with the
observed field names. CI also reads test lock 394166 and checks for an unknown
lock against the RAS test account when the `RAS_TEST_API_KEY` repository secret
is set. Replacing a code rotates a real test lock, so that test runs only from
the manually started *RAS test-lock replacement* workflow, or locally from
`backend/` with the project `.env`, which is Compose syntax, not shell:
`RAS_LIVE_ADVANCE=true uv run --env-file ../.env pytest tests/web/test_ras_test_account.py -rs`.
It uses test lock 394168.

## Available Python REST interface

OpenAPI: `http://localhost:3000/api/v1/openapi.json`; interactive docs:
`http://localhost:3000/api/v1/docs`. Both are routed through the Caddy
development edge; Django's port is not published to the host.

| Access | Operations |
|---|---|
| Public | `GET /api/v1/health` (checks PostgreSQL) |
| Authenticated | `GET /api/v1/schools`, `GET /api/v1/inventory/{schoolId}` |
| Staff | Create schools, school years, floors, classrooms, classes, locker units and lockers through matching collection endpoints |
| Staff | `PATCH /api/v1/school-years/{id}/booking-window` with `{"enabled": true/false}` (the only way to release a year; new years start unreleased) |
| Staff | `PATCH /api/v1/classes/{id}/classroom` with `{"classroom_id": "UUID"}` |
| Staff | `PATCH /api/v1/lockers/{id}/condition` with `{"serviceable": true/false}` |
| Verified guardian | `GET /api/v1/pupil-class-options`: classes in selectable school years |
| Verified guardian | Create/list own pupils |
| Verified guardian | `PUT /api/v1/pupils/{id}` with `{"first_name", "last_name", "class_id": "UUID" or null}`: replace the pupil's name and current class in one transaction; the class must be in a selectable school year, and existing holds and bookings keep the class they were made with |
| Verified guardian | Create/list/release own holds; list own bookings and create/list support tickets |
| Verified guardian | `POST /api/v1/holds/{id}/checkout` with an empty object: start or resume the payment of an own active hold; returns the attempt `id`, `status`, `checkout_url` and the hold's `expires_at` ([checkout](#checkout)) |
| Verified guardian | `POST /api/v1/payment-attempts/{id}/check`: ask the provider about an own payment attempt and apply a definite outcome; returns the attempt `id`, `status` (`booked`, `pending`, `failed` or `closed`), `checkout_url` and `booking_id` ([checkout](#checkout)) |
| Verified guardian | `GET /api/v1/overview`: own children, current and past bookings, and the booking release of the guardian school |
| Verified guardian | `POST /api/v1/bookings/{id}/access-code/reveal`: the code that currently opens the locker of an own current, confirmed booking whose code change is `ready`; read from the code system on demand, sent with `Cache-Control: no-store` and never stored. 404 for another guardian's booking, 409 while the code is not ready, 503 when the code system cannot answer |
| Verified guardian | `GET /api/v1/pupils/{id}/locker-map`: floors with plan paths, rooms and normalized `x`/`y` map anchors, the pupil's classroom, and every compartment of the released year with status `free`, `taken`, `out_of_service` or `held_by_pupil`, plus the pupil's active hold with `payment_pending` while it has an open payment attempt; never who holds or booked a locker. Anchors use the 0–10,000 range per axis, with zero meaning unannotated. 409 while booking is closed, the class is not in the released year, or the pupil already has a booking ([locker picker](locker-picker.md)) |

Exact payloads and response schemas are in OpenAPI. Staff creates return the new
UUID. Collection reads for pupils, holds, bookings and support return
`{"items": [...], "count": N}` with `limit`/`offset` pagination. The initial inventory
snapshot rejects more than 5,000 rows in any component rather than silently
truncating. It excludes code system assignments, lock references and all pupil/credential data.

Guardian IDs come from the authenticated principal, never a submitted owner ID.
Unknown and other guardians' pupil/hold IDs return 404. Missing login
returns 401, unverified mailbox or missing staff role returns 403, invalid
relationships return 422, and conflicting claims return 409.

Class options include the current and upcoming school years before the upcoming
year is released for booking, and only the upcoming year once it is released.
An upcoming year appears only after staff configure at least one class. When
creating a pupil, an optional `class_id` must refer to a class in these options;
omitting it leaves the pupil's class unknown. The server assigns new pupils to
the guardian portal's school (`GUARDIAN_SCHOOL_SLUG`, or the only school); when
none can be determined, creating a pupil returns 503.

This is a create/read foundation, not unrestricted CRUD. Pupil transfers,
deletion, subgroup eligibility and staff recovery operations need explicit
policies before endpoints are added. Class changes are supported by
`PUT /api/v1/pupils/{id}`; existing hold and booking class snapshots remain
unchanged.

### Exclusive holds

`POST /api/v1/holds` takes `{"pupil_id": "UUID", "locker_id": "UUID"}`.
The server holds the locker in the school's released year; the client does not
choose the year. The pupil's current class must belong to that year, otherwise
the hold is rejected with 409 (unknown class or a class of another year). The
hold stores the class label at selection time, and the booking copies it, so later
class changes do not rewrite claims or the booking history.
It returns the hold UUID, locker/pupil/year UUIDs, class label, status and absolute expiry.
Release through `POST /api/v1/holds/{id}/release` with an empty object.

- Selection expires exactly 15 minutes after the database-clock selection time.
  Retrying the same pupil/locker returns the existing hold without extending it,
  even if the pupil's class changed since; the class check applies to new selections.
- Acquire/release lock the school year first, then the relevant records, inside
  PostgreSQL transactions. The booking switch uses the same year lock. This
  deliberately serialises short hold operations within a year; it is a simple
  initial correctness boundary, not a realtime scaling architecture.
- Expired active rows are marked expired under that lock before a new claim.
  Read responses report an expired hold even before its stored status is updated.
  An expiry is therefore effective without an always-running cleanup job.
- A pupil must explicitly release their existing hold before selecting a different
  locker. Staff closure prevents new selections but does not revoke existing
  holds; they can still be paid.
- An unavailable, held, booked, wrong-school or out-of-service locker is rejected.
  No websocket is required for exclusivity.
- Access dates are explicit, with an exclusive end date. The initial API rejects
  overlapping school-year access intervals as a safety guard; it does not infer
  rental dates or implement overlapping-term access.

### Checkout

`POST /api/v1/holds/{id}/checkout` starts the payment of an active hold before its
deadline ([ADR 0004](../adr/0004-booking-states-and-sumup-payment.md)); otherwise it
returns 409, and 404 for another guardian's hold. Price and currency come from the
hold's school year, never from the request. The hold gets one open payment
attempt whose id is the provider reference; it is saved before the provider is
called, outside any database transaction. Repeating the call returns the stored
checkout without contacting the provider. The provider sends the guardian back to
`/konto/zahlung/{attempt id}`. If the provider is unreachable or gives no
definite answer, the attempt becomes `unknown` and the call returns 503; a retry
starts the payment again with the same reference, and the provider returns the
checkout it already has for it. If the attempt was closed while the provider
answered, the call returns 409 and hands out no link.

While a hold has an open attempt, its locker stays held after the deadline: it is
not expired, still blocks other selections and the locker map, is not reported as
expired, cannot be released (409), and its locker cannot be taken out of service.

`POST /api/v1/payment-attempts/{id}/check` resolves an attempt; 404 for another
guardian's attempt. The provider is asked outside any database transaction and
its answer applied in one transaction under the same locks as holding and
releasing:

| Provider says | Result | Local change |
|---|---|---|
| paid, reference/amount/currency match | `booked` | booking confirmed, attempt `succeeded`, hold `consumed` |
| paid, but mismatching or booking invalid | `pending` | none; error logged, the next check retries |
| declined | `failed` | none; the guardian may retry at the same `checkout_url` |
| closed | `closed` | attempt `failed`, hold `expired` after its deadline, otherwise `released` |
| open | `pending` | none |
| not asked: no checkout created yet, before the hold deadline | `pending` | none |
| not asked: no checkout created yet, after the hold deadline | `closed` | attempt `failed`, hold `expired` |
| no answer | 503 | none |

An attempt already `succeeded` or `failed` answers from the database without
asking the provider, so repeated checks converge on one booking.

`locker-web reconcile_payments` applies the same check to every open attempt, for
guardians who never come back from SumUp, and prints how many were booked, closed,
still open or unanswered. An attempt the provider does not answer for is retried on
the next run. Development Compose runs it every minute in the `payments-reconciler`
service; production scheduling and alerting are not set up yet (#143).

`locker-web mark_stalled_codes` runs in the same loop. It turns a locker's code change
that has been `pending` for more than five minutes into `error` for staff, without
calling the code system, and prints how many it marked. Because the reconciler can
book payments, it registers the same code systems as the backend.

The provider is SumUp Hosted Checkout, reached through the `sumup` SDK behind the
`PaymentProvider` port. The reference is SumUp's `checkout_reference`; a 409 for an
existing reference is answered by listing checkouts with that reference. Server
errors, rate limits, rejected credentials, timeouts and a checkout without a hosted
payment page all count as no definite answer. Reading a checkout maps SumUp's
`PENDING`, `FAILED`, `PAID` and `EXPIRED` to open, declined, paid and closed; a 404,
an unknown status, an amount that is not whole cents or another merchant is no definite answer either,
never closed. `SUMUP_API_KEY` and
`SUMUP_MERCHANT_CODE` configure the account. Without them the server refuses to
start unless `DJANGO_DEBUG=true`; in development, paying then returns 503 before an
attempt is saved. Use a sandbox key (`sup_sk_…`) outside production. Tests never
reach SumUp, except an opt-in sandbox smoke test that runs when both variables are
set in the environment.

### Authentication and agents

Use allauth's headless **browser** interface under `/_allauth/browser/v1/`. The
React app reaches it **same-origin** through Caddy on port 3000
([`Caddyfile`](../../frontend/caddy/Caddyfile)). Caddy forwards only the
allauth browser API and `/api/*` to Django, with paths unchanged. Other traffic,
including account callback pages, goes to Webpack Dev Server.
See [ADR 0002](../adr/0002-parent-account-security.md) for the security baseline.

1. `GET config` sets a CSRF cookie.
2. `POST auth/signup` with `email`, `password`, `first_name` and `last_name`
   creates an unverified account and emails a 6-digit verification **code**
   (3 attempts, valid for 15 minutes).
   The 401 response lists the pending `verify_email` flow. A signup for an existing
   address returns the same response and only emails the existing owner
   (enumeration protection).
3. `POST auth/email/verify` with the code as `key` verifies the mailbox **and logs
   in the pending signup session** (200). Codes only work in the browser session
   that signed up; elsewhere they return 409. `POST auth/email/verify/resend`
   sends a new code.
4. `POST auth/login` authenticates with email/password (200). Wrong password and
   unknown email return the same 400. After 5 failures for one email in 5 minutes,
   further attempts, even correct ones, return 400 `too_many_login_attempts`. An
   unverified account gets 401 with a pending `verify_email` flow and a new code.
5. `POST auth/password/request` sends a reset email; `POST auth/password/reset`
   takes the reset `key` and new `password`.
6. `DELETE auth/session` logs out; `GET auth/session` reads the current session.

Retain cookies and send the `csrftoken` value as `X-CSRFToken` on unsafe requests
to both APIs. Login rotates the CSRF token, so use the latest cookie. Scripts and
agents can use the same verified-account session flow; scoped machine tokens,
delegation and independently audited agent permissions are not implemented.
Email verification proves control of a mailbox, not guardianship.

Parent-facing React routes: `/registrieren` (signup), `/registrieren/bestaetigen`
(code entry and resend), `/anmelden` (sign in) and `/konto` (signed-in overview in
design B: own children, current and past bookings, and whether management has
released a school year for booking; the header account menu holds page links and
Abmelden; redirects to `/anmelden` without a session) and
`/konto/schliessfach/:pupilId` (the [locker picker](locker-picker.md) draft) and
`/konto/zahlung/:attemptId` (back from the payment page: checks the attempt, again every
few seconds while it is pending, and opens the overview once the locker is booked). A child can be booked for
the released year only when its current class belongs to that year and it has no
active booking. Bookings show the class label they were booked with.
The released year is the guardian school's year with `booking_enabled` whose
`booking_opens` has passed. There is no booking deadline: a released year stays
bookable (overview and holds) until staff withdraw it via the booking-window switch.
At most one year per school is released at a time: the database enforces it and
the booking-window switch answers 409 while another year of the school is enabled.
Each school has a counting system (`School.class_system`, an ID with one backend
implementation per system in `booking/class_systems/`). It reads, validates and
promotes the school's class labels; creating a class whose label it cannot read
answers 422, and a readable label is stored in its canonical form (`07a` becomes
`7A`). `SchoolClass` exposes `from_label`, `label` and `next_grade`; systems with
different class structures keep their own representation. `grade_track` uses
dedicated `Grade` and `Track` value types, with configurable grade ranges and track
labels. Its default has tracked grades 5-10 (`7A`) and untracked grades 11-12
(`10A` becomes `11`); grade 12 is final.
Enabling the switch moves every pupil whose class belongs to the school's preceding
year (latest `access_starts` before the released year's) into the class one grade up
in the released year, in the same transaction: `7A` becomes `8A`. Pupils in the final
grade, with a label the counting system cannot read, or without a matching class in
the released year keep their old class, cannot book, and come back as
`unresolved_pupils` in the switch's response
`{"id", "unresolved_pupils": [{"id", "first_name", "last_name", "class_label"}]}`.
Enabling again is safe and only moves pupils still in the preceding year; disabling
changes no class. Holds and bookings keep the class label they were taken with.
The overview shows one school year as current: the released year, otherwise the
running one. Releasing a new year therefore moves the previous year's bookings to
the history (display only; codes stay valid until the access term ends, see ADR
0004), and the booking cards and offers always refer to the same year. Only paid
(confirmed) bookings are shown. Guardians book for one school until multi-tenancy:
`GUARDIAN_SCHOOL_SLUG`, or the only school when unset. Password-reset
screens are not implemented yet; reset emails still point at unimplemented
frontend paths. Mailpit captures test email in local development and CI only.
Open the local test inbox at `http://localhost:8025`; it does not send email to
actual families.

## Local startup and validation

From the workspace or repository root:

```sh
just up
```

This serves the React app and Django API through Caddy on port 3000, and the
local email inbox on 8025. Webpack Dev Server, Django, and PostgreSQL have no
host-published ports. Dependencies are installed in the
Python image; initial migrations run before the development server starts.
PostgreSQL has a persistent volume.

`just env` creates missing local configuration and generates a development Django
secret without replacing existing secrets; it does not print values. Keep the
existing PostgreSQL password stable once the volume exists. The template's
`change-me` PostgreSQL password is development-only. Do not reuse it in production.
Startup reads the Django secret from the refreshed local file, not an outdated
value loaded into `just` before the environment recipe ran.

From the **repository root**:

```sh
just createsuperuser  # Interactive staff account, no default credentials
just migrate
just test            # Existing Python tests plus real PostgreSQL API/concurrency tests
just test-pg         # Only PostgreSQL-backed web tests
just test-db         # Web tests on a fresh throwaway PostgreSQL (tmpfs, port 55432); args go to pytest
just test-db-seed    # Keep a throwaway DB running with synthetic parents and the demo family
just seed            # Seed synthetic parents, a demo school with a released year and a demo family into the running stack
just test-db-down    # Discard the throwaway DB
just test-tools      # Existing 43 importer/assignment tests, no database required
just down            # Stops services; keeps database volumes
```

The backend image includes tests and dev dependencies for local validation.
Re-run `just up` after changing Python code: this initial image does not bind-mount
the host package/virtualenv. No synthetic inventory is seeded automatically. `just seed` adds a demo school
with two history years and a released current year; for
`verified-parent@example.invalid` Mila is booked for the released year and Jonas can still book; otherwise create staff-managed reference data
through the Python API before adding pupils. With `RAS_API_KEY` set,
`just seed --ras-test-locks` also assigns Mila's three booked lockers to the RAS
test locks 394166–394168. This lets you read and advance real test-lock codes
manually. Without this option, seeded lockers keep no code system.

For host-side targeted tests, prefer `just test-db tests/web/test_accounts.py -k signup`:
it needs only Docker and uv, not the compose stack. `just test-db-seed` stores
synthetic accounts with production Argon2id hashing for manual login exploration
and refuses to run outside debug/test settings. Tests use a separate Django
test database; concurrency acceptance must not substitute SQLite. Test settings
use an in-memory email backend and test-only configuration, never production
credentials.

## Explicitly not finished

- A guardian booking UI. The legacy React/Express/MySQL booking form was removed
  (kept on the `backup/legacy-express-mysql` branch); the 15-minute hold API has
  no screen yet, and no legacy MySQL data is imported.
- Webhooks and refunds. A hold with an open attempt cannot be released; the
  payment is left to SumUp. Bookings are created only by a verified payment check; there is no
  create-booking endpoint and no client-supplied `paid` flag.
- Code provisioning/rotation/reveal in booking, encrypted credential writes and
  master-code management.
- Staff support workflow, WhatsApp delivery, access revocation and retention.
- Production hosting/DSGVO approval, AVV, TLS/proxy settings, SMTP delivery,
  least-privilege runtime database roles, encrypted disks/backups and restore
  testing. Names/email are **not field-encrypted** by this implementation.

[Development Compose](../../frontend/docker-compose.dev.yml) runs Django's
development server with debug enabled and a PostgreSQL initialisation user;
this is **not** a production deployment. Runserver, Mailpit, test settings,
debug mode and the local database password must not be shipped as production
configuration.

Issue [#46](https://github.com/rrahn/spind/issues/46) remains open: PostgreSQL
lockers now have UUIDs, but legacy UUID backfill and consumer migration are still
outstanding.
