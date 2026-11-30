"""4.3 smoke: avisia views redirect anonymous users (1.1) — no DB hit."""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
import django

django.setup()

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from cabal.apps.avisia.core import (
    clear_customers,
    get_customers,
    upload_customers,
)

rf = RequestFactory()
views = [
    ("GET", get_customers),
    ("POST", upload_customers),
    ("POST", clear_customers),
]
for method, view in views:
    req = rf.get("/") if method == "GET" else rf.post("/")
    req.user = AnonymousUser()
    resp = view(req)
    assert resp.status_code == 302, (view.__name__, resp.status_code)
    assert "login" in str(resp.headers.get("Location", ""))

print("test_avisia_auth OK")
