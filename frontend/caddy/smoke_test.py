import http.cookiejar
import json
import os
import re
import unittest
import urllib.error
import urllib.request

EDGE_URL = os.environ.get(
    "EDGE_URL",
    f"http://127.0.0.1:{os.environ.get('APP_PORT', '3000')}",
)


class CaddyEdgeSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cookies = http.cookiejar.CookieJar()
        cls.client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cls.cookies)
        )

    def request(self, path, method="GET", headers=None, data=None, timeout=10, read_body=True):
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
            body = response.read() if read_body else b""
            return response.status, response.headers, body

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

    def test_django_internal_routes_are_not_forwarded(self):
        for path in ("/admin/", "/accounts/", "/_allauth/internal/"):
            with self.subTest(path=path):
                status, _, body = self.request(path, headers={"Accept": "text/html"})
                self.assertEqual(status, 200)
                self.assertIn('<div id="root"></div>', body.decode())

    def test_hot_reload_event_stream_reaches_frontend(self):
        status, headers, _ = self.request(
            "/__webpack_hmr",
            headers={"Accept": "text/event-stream"},
            timeout=10,
            read_body=False,
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/event-stream")


if __name__ == "__main__":
    unittest.main()
