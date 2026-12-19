# The React app calls Django same-origin through a proxy

Django renders no UI (`HEADLESS_ONLY`). The React SPA is the only user interface
and talks to Django over HTTP JSON: allauth under `/_allauth/browser/v1/*` and the
Django Ninja domain API under `/api/v1/*`. The browser only ever talks to one
origin. In development Caddy is the only published web entry point. It forwards
those two prefixes unchanged to Django and sends all other requests to the
Webpack Dev Server for SPA assets, deep links, and the hot-reload WebSocket.

The user chose this over cross-origin CORS calls to port 8000 because it keeps
session and CSRF cookies first-party (`SameSite=Lax`, unaffected by third-party
cookie blocking), needs no credentialed-CORS allow-list that could be
misconfigured, avoids preflight requests and matches production. Revisit only if
the API must serve other origins. A native app would use allauth's `app` client
with tokens instead.

Django Ninja mounts the domain API at `/api/v1/`, so the version is part of the
API contract rather than a proxy rewrite. The Caddy route matches `/api/*`, so a
future breaking API can be mounted beside v1 without edge-config changes.

## Edge and forwarding boundary

Only Caddy publishes the app/backend web port, bound to localhost in
development. Webpack Dev Server and Django have no host-published ports. The
[development Compose stack](../../frontend/docker-compose.dev.yml) separates
direct connections:

| Network | Services | Purpose |
| --- | --- | --- |
| `edge` | Webpack Dev Server, Caddy | Serve the frontend; Webpack can still fetch Yarn packages. |
| `api` (internal) | Caddy, Django | Forward API and account requests to Django. |
| `data` (internal) | Django, PostgreSQL, Mailpit | Access the database and capture test email. |
| `inbox` | Mailpit | Publish the test inbox to host loopback. |

Mailpit is for local development and CI only. Production uses its own mail
configuration; Mailpit is not included in production deployment configuration.
Docker Desktop can allow containers to reach Mailpit's published web inbox by
container IP, so the disposable test inbox is not treated as an isolation
boundary. The
smoke test still verifies that Webpack and Caddy cannot reach PostgreSQL or
Mailpit's SMTP listener directly, and that Webpack cannot reach Django.
These networks limit other direct connections; they do not change which
requests Caddy forwards. The public backend surface is limited to
`/api/*` and `/_allauth/browser/v1/*`; Django admin and
its non-headless account URLs are not routed to Django from the browser.
The edge smoke test ([`smoke_test.py`](../../frontend/caddy/smoke_test.py))
holds the approved published ports and Caddy upstreams. It discovers probe
paths from the public and internal URL groups declared in
[Django's URL config](../../backend/locker_tools/web/urls.py) and checks Caddy
against that declaration. Public means reachable through Caddy; Django still
enforces authentication and authorization.

Caddy preserves the browser's `Host` for Django and supplies forwarding
metadata. Caddy is the trusted edge; Django and Webpack Dev Server are not
exposed as alternate entry points. Do not configure Caddy to trust arbitrary
client-supplied forwarding headers. In production, trust forwarding metadata
only from a known upstream proxy, and enable Django's secure-proxy setting only
when Django can be reached exclusively through the TLS-terminating trusted edge.

The shared [`routes.caddy`](../../frontend/caddy/routes.caddy) snippet contains
only the Django routes. A production Caddy site can import that same snippet and
replace the dev-server fallback with static-file serving and SPA fallback.
Build with `yarn build` in `frontend/` and deploy the contents of `dist/` to
`/srv/spind`. Node is used at build time only; Caddy serves the SPA and assets
without a frontend runtime or a hot-reload socket.

```caddyfile
import routes.caddy

example.com {
	import django_routes

	handle {
		root * /srv/spind
		try_files {path} /index.html
		file_server
	}
}
```

Production deployment, TLS rollout, and operational hardening remain out of
scope here and are tracked separately.
