import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-for-serving-requests")
os.environ.setdefault("POSTGRES_PASSWORD", "change-me")

from .settings import *  # noqa: F403
from .settings import INSTALLED_APPS as BASE_INSTALLED_APPS

CODE_SIMULATOR_ENABLED = True
INSTALLED_APPS = list(dict.fromkeys([*BASE_INSTALLED_APPS, "locker_tools.web.code_simulator"]))

ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
# Test-only: a fast hasher keeps the suite quick. Tests that cover real hashing opt into Argon2id explicitly.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# Lets startup pass; tests/web/conftest.py clears the key again so no test reaches SumUp by accident.
SUMUP_API_KEY = "test-only-not-a-sumup-key"
SUMUP_MERCHANT_CODE = "MTEST"
# No test may reach the real RASLock API.
RAS_API_KEY = ""
