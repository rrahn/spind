# API-only RAS-inspired simulator

The simulator has **no web UI**. A caller supplies a locker UID and receives a
new six-digit simulated code. It is a small Django app
(`backend/locker_tools/web/ras_simulator`) that stores its state in PostgreSQL;
it is not connected to bookings or the locker inventory.

## Contract

```http
POST /api/ras-simulator/locks/{lockerUid}/code
Authorization: Bearer <simulator-token>
```

Through the app server (port 3000) the same endpoint is reachable as
`/api/v1/ras-simulator/locks/{lockerUid}/code` via the Django proxy.

No request body, booking reference, dates or allocation ID is required.

```json
{
  "lockerUid": "f70e2490-794c-478e-a82d-9908a120fe37",
  "code": "001234"
}
```

Codes are strings to preserve leading zeroes. Each successful request generates
a code different from the immediately preceding code for that UID and stores
the replacement encrypted. Codes are not globally unique across lockers.
Concurrent requests are serialised; only the last committed code is current.
Responses have `Cache-Control: no-store` and `X-RAS-Simulator: true`.

UIDs accept 1-80 letters, digits, underscores or hyphens, including UUIDs.
The simulator accepts caller-supplied UIDs; it does not register inventory or
verify that a locker exists. Automatic UUID assignment and inventory integration
are deferred to [issue #46](https://github.com/rrahn/spind/issues/46).

Errors: 401 missing/incorrect token, 404 simulator disabled, 405 wrong method,
422 invalid UID, 500 storage or decryption failure. This endpoint intentionally
generates a new code on every request: it is **not idempotent**. Retrying after
a lost response generates another code. The caller should serialise requests
per UID and retain the most recent result. Booking/payment authorisation and
reliable provider retries belong in the future integration, not this minimal
simulator.

## Enable locally

In the project-root `.env` (ignored by Git), set:

```dotenv
RAS_SIMULATOR_ENABLED=true
RAS_SIMULATOR_TOKEN=<at-least-32-characters>
RAS_SIMULATOR_KEY=<64-hexadecimal-characters>
```

Generate two independent values, one for each secret:

```sh
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Start the local stack with `just up`, then (export the token in your shell first):

```sh
curl --fail-with-body --request POST \
  --header "Authorization: Bearer $RAS_SIMULATOR_TOKEN" \
  http://localhost:8000/api/ras-simulator/locks/f70e2490-794c-478e-a82d-9908a120fe37/code
```

The simulator is disabled by default. When enabled, Django refuses to start
with a token shorter than 32 characters or a key that is not 64 hex digits.
Keep the encryption key stable across restarts; codes stored under another key
cannot be decrypted and the endpoint answers 500 for those UIDs.
Keep this development service on localhost; its shared token is not parent/staff
authentication. Never enable it against production data.

## Persistence

`ras_simulator_lock` stores the UID, the AES-256-GCM encrypted current code
(base64 of nonce + ciphertext + tag, UID as associated data) and a generation
counter. The key stays outside the database. A row lock inside a transaction
prevents lost updates. No plaintext codes are logged or stored.

Codes from the former Express/MySQL simulator are not migrated; the next request
for a UID starts a fresh sequence.

## Tests

`just test-db tests/web/test_ras_simulator.py` runs the simulator tests on a
throwaway PostgreSQL. They cover configuration validation, token/UID
validation, the response shape, removed endpoints, explicit failures, encrypted
persistence, code replacement and concurrent requests.

## Limits

The [Euro-Locks RAS page](https://www.euro-locks.com/en/products/smart-locks/remote-allocation-system/)
is product inspiration, not a verified API contract. **These codes cannot open
real locks.** Six digits and replacement semantics are simulation choices,
not claims about real RAS behaviour. This does not emulate offline-lock
revocation, door telemetry, master codes, payment, or booking entitlement.
