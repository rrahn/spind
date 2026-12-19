import base64
import http.client
import http.cookiejar
import json
import os
import re
import secrets
import subprocess
import unittest
import urllib.error
import urllib.parse
import urllib.request

EDGE_URL = os.environ.get(
    "EDGE_URL",
    f"http://127.0.0.1:{os.environ.get('APP_PORT', '3000')}",
)
COMPOSE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "docker-compose.dev.yml"
)

# Approved exposure. Changing any of these is a deliberate security decision.
PUBLISHED_PORTS = {("caddy", 80), ("mailpit", 8025)}
CADDY_UPSTREAMS = {"backend:8000", "app:3000"}

# URL includes are prefixes, not endpoints. Probe their children instead.
LIST_DJANGO_ROUTES = r"""
import json, re
from django.urls import URLResolver, get_resolver
from django.urls.resolvers import RoutePattern
from locker_tools.web.urls import internal_urlpatterns, public_urlpatterns

assert get_resolver().url_patterns == public_urlpatterns + internal_urlpatterns, "Unclassified Django URLs"
SAMPLES = {"int": "1", "uuid": "00000000-0000-0000-0000-000000000000"}
def fragment(pattern):
    if isinstance(pattern, RoutePattern):
        return re.sub(r"<(?:(\w+):)?\w+>", lambda m: SAMPLES.get(m.group(1), "x"), str(pattern)), True
    text = str(pattern).lstrip("^")
    literal = re.split(r"[\\()\[\]?*+.$|{]", text, maxsplit=1)[0]
    return literal, literal == text.rstrip("$")
def walk(patterns, prefix):
    for entry in patterns:
        part, complete = fragment(entry.pattern)
        if isinstance(entry, URLResolver) and complete:
            yield from walk(entry.url_patterns, prefix + part)
        else:
            yield prefix + part
print(json.dumps({
    "public": sorted(set(walk(public_urlpatterns, "/"))),
    "internal": sorted(set(walk(internal_urlpatterns, "/"))),
}))
"""


def compose(*args):
    env_file = os.environ.get("COMPOSE_ENV_FILE")
    command = [
        "docker",
        "compose",
        *(["--env-file", env_file] if env_file else []),
        "-f",
        COMPOSE_FILE,
        *args,
    ]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def tcp_probe(source, host, port):
    return compose(
        "exec",
        "-T",
        source,
        "sh",
        "-c",
        'if busybox nc -z -w 2 "$1" "$2"; then echo open; '
        'else status=$?; [ "$status" -eq 1 ] || exit "$status"; echo closed; fi',
        "probe",
        host,
        str(port),
    ).strip()


def raw_request(path, headers=None):
    """Send the path byte-for-byte, without client-side normalization."""
    url = urllib.parse.urlsplit(EDGE_URL)
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
    try:
        connection.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", (headers or {}).get("Host", url.netloc))
        connection.endheaders()
        response = connection.getresponse()
        response.read()
        return response.status, response.headers
    finally:
        connection.close()


def served_by_django(headers):
    # Django sets this header; the frontend dev server does not.
    return headers.get("X-Frame-Options") == "DENY"


class CaddyEdgeSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cookies = http.cookiejar.CookieJar()
        cls.client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cls.cookies)
        )

    def request(self, path, method="GET", headers=None, data=None, timeout=10):
        request = urllib.request.Request(
            EDGE_URL + path,
            data=data,
            headers=headers or {},
            method=method,
        )
        try:
            response = self.client.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def test_versioned_api_reaches_django(self):
        status, headers, body = self.request("/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertEqual(json.loads(body), {"status": "ok", "database": "postgresql"})

    def test_account_api_preserves_csrf_cookie_and_token_flow(self):
        status, _, _ = self.request("/_allauth/browser/v1/config")
        self.assertEqual(status, 200)
        csrf = next(
            (cookie.value for cookie in self.cookies if cookie.name == "csrftoken"),
            None,
        )
        self.assertIsNotNone(csrf, "allauth config should set the CSRF cookie")

        payload = json.dumps({}).encode()
        status, _, _ = self.request(
            "/_allauth/browser/v1/auth/signup",
            method="POST",
            headers={"Content-Type": "application/json"},
            data=payload,
        )
        self.assertEqual(status, 403, "a missing CSRF header must be rejected")

        status, headers, body = self.request(
            "/_allauth/browser/v1/auth/signup",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-CSRFToken": csrf,
                # Browsers send Origin; Django rejects it unless it matches the forwarded Host.
                "Origin": EDGE_URL,
            },
            data=payload,
        )
        self.assertNotEqual(status, 403, "the current CSRF token should be accepted")
        self.assertLess(status, 500, body.decode(errors="replace"))
        self.assertEqual(headers.get_content_type(), "application/json")

    def test_spa_routes_and_assets_stay_on_frontend(self):
        status, _, body = self.request("/registrieren", headers={"Accept": "text/html"})
        self.assertEqual(status, 200)
        html = body.decode()
        self.assertIn('<div id="root"></div>', html)

        script = re.search(r'<script[^>]+src="([^"]+)"', html)
        self.assertIsNotNone(script, "SPA entry script should be present")
        status, _, _ = self.request(script.group(1))
        self.assertEqual(status, 200)

        for path in ("/assets/key-lock.png", "/public/assets/key-lock.png"):
            with self.subTest(path=path):
                status, headers, _ = self.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_content_type(), "image/png")

    def test_hot_reload_websocket_reaches_frontend(self):
        url = urllib.parse.urlsplit(EDGE_URL)
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(
            "GET",
            "/ws",
            headers={
                "Connection": "Upgrade",
                "Upgrade": "websocket",
                "Origin": EDGE_URL,
                "Sec-WebSocket-Key": base64.b64encode(secrets.token_bytes(16)).decode(),
                "Sec-WebSocket-Version": "13",
            },
        )
        with connection.getresponse() as response:
            self.assertEqual(response.status, 101)
            self.assertEqual(response.headers.get("Upgrade", "").lower(), "websocket")


class EdgeExposureTests(unittest.TestCase):
    def test_only_approved_ports_are_published_on_localhost(self):
        output = compose("ps", "--format", "json").strip()
        containers = (
            json.loads(output)
            if output.startswith("[")
            else [json.loads(line) for line in output.splitlines()]
        )
        published = [
            (container["Service"], publisher["TargetPort"], publisher["URL"])
            for container in containers
            for publisher in container.get("Publishers") or []
            if publisher.get("PublishedPort")
        ]
        # A list, not a set: a second host port for the same service must fail.
        self.assertCountEqual(
            [(service, port) for service, port, _ in published], PUBLISHED_PORTS
        )
        for service, port, address in published:
            with self.subTest(service=service, port=port):
                self.assertEqual(address, "127.0.0.1")

    def test_caddy_forwards_only_to_approved_services(self):
        config = json.loads(
            compose(
                "exec",
                "-T",
                "caddy",
                "caddy",
                "adapt",
                "--config",
                "/etc/caddy/Caddyfile",
            )
        )
        self.assertEqual(config.get("admin"), {"disabled": True})
        upstreams = set(re.findall(r'"dial":\s*"([^"]+)"', json.dumps(config)))
        self.assertEqual(upstreams, CADDY_UPSTREAMS)

    def test_django_routes_are_reachable_only_when_approved(self):
        output = compose(
            "exec",
            "-T",
            "backend",
            "uv",
            "run",
            "--no-sync",
            "locker-web",
            "shell",
            "-v",
            "0",
            "-c",
            LIST_DJANGO_ROUTES,
        )
        routes = json.loads(output)
        for group, exposed in (("public", True), ("internal", False)):
            self.assertTrue(routes[group], f"No {group} Django routes discovered")
            for route in routes[group]:
                with self.subTest(route=route, group=group):
                    _, headers = raw_request(route)
                    self.assertEqual(served_by_django(headers), exposed)

    def test_path_tricks_do_not_reach_unapproved_django_pages(self):
        for path in (
            "/api/../admin/",
            "/api/%2e%2e/admin/",
            "/api/..%2fadmin/",
            "//admin/",
            "/%61dmin/",
            "/API/../admin/",
            "/_allauth/browser/v1/../../_allauth/app/v1/config",
            "/_allauth/app/v1/config",
        ):
            with self.subTest(path=path):
                status, headers = raw_request(path)
                # Caddy matches case-insensitively, but Django answering 404 exposes nothing.
                self.assertTrue(not served_by_django(headers) or status == 404, status)

    def test_forged_host_is_rejected_by_django(self):
        status, _ = raw_request("/api/v1/health", headers={"Host": "evil.example"})
        self.assertEqual(status, 400)


class NetworkIsolationTests(unittest.TestCase):
    def test_direct_connections_are_limited_to_shared_networks(self):
        # Confirm the probe works in each source container before using it to deny access.
        self.assertEqual(tcp_probe("app", "caddy", 80), "open")
        self.assertEqual(tcp_probe("caddy", "backend", 8000), "open")

        for target, ports, sources in (
            ("backend", (8000,), ("app",)),
            ("postgres", (5432,), ("app", "caddy")),
            # The dev-only inbox UI is intentionally not an isolation boundary.
            ("mailpit", (1025,), ("app", "caddy")),
        ):
            container_id = compose("ps", "-q", target).strip()
            self.assertTrue(container_id, f"{target} is not running")
            output = subprocess.check_output(
                [
                    "docker",
                    "inspect",
                    "--format",
                    "{{json .NetworkSettings.Networks}}",
                    container_id,
                ],
                text=True,
            )
            # Probe real addresses, not service names: missing DNS alone is not isolation.
            addresses = {
                network[key]
                for network in json.loads(output).values()
                for key in ("IPAddress", "GlobalIPv6Address")
                if network[key]
            }
            self.assertTrue(addresses, f"{target} has no network addresses")
            for source in sources:
                for address in sorted(addresses):
                    for port in ports:
                        with self.subTest(
                            source=source, target=target, address=address, port=port
                        ):
                            self.assertEqual(tcp_probe(source, address, port), "closed")

    def test_django_reaches_mailpit_smtp_and_host_reaches_its_inbox(self):
        compose(
            "exec",
            "-T",
            "backend",
            "python",
            "-c",
            "import os, smtplib\n"
            "with smtplib.SMTP(os.environ['EMAIL_HOST'], int(os.environ['EMAIL_PORT']), timeout=5) as smtp:\n"
            "    code, message = smtp.noop()\n"
            "    if code != 250:\n"
            "        raise RuntimeError((code, message))",
        )
        mail_port = os.environ.get("MAIL_PORT", "8025")
        with urllib.request.urlopen(
            f"http://127.0.0.1:{mail_port}/readyz", timeout=5
        ) as response:
            self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main()
