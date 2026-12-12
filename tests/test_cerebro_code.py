"""Smoke test for the cerebro Excel generator.

Plain script (no Django test runner — the test DB would hit prod Postgres).
Exercises:
  - generate_customer_shorthand mapping rules
  - generate_excel POST/JSON guards (400s)
  - full Excel generation with a patched IPN lookup (no DB/HTTP),
    verifying sheet names, prefixed IPN cells and the 10% total row.
"""

import io
import os
import sys
from unittest import mock

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
sys.path.insert(0, "/home/b/Sites/justusbrothers.shop/Cabal")

import django  # noqa: E402

django.setup()

import pandas as pd  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from cabal.apps.cerebro import core as cerebro_core  # noqa: E402

FAKE_IPN = "IPN-FAKE-1"


def make_req(method, body):
    rf = RequestFactory()
    if method == "GET":
        req = rf.get("/")
    else:
        req = rf.post("/", data=body, content_type="application/json")
    req.user = AnonymousUser()
    return req


def make_payload():
    return {
        "parsedCustomers": {
            "OG01": {
                "info": {"code": "OG01"},
                "items": [
                    {
                        "qty": 2,
                        "comic": "Batman 1",
                        "publisher": "DC",
                        "lunar": "L1",
                        "focDate": "2026-01-01",
                        "price": 4.99,
                    }
                ],
            }
        },
        "lunarOrders": {},
        "penguinOrders": {},
    }


def main():
    # 1. Customer shorthand rules.
    sh = cerebro_core.generate_customer_shorthand
    assert sh("OG01") == "Arik", sh("OG01")
    assert sh("SUB01") == "MetalWiz", sh("SUB01")
    assert sh("john smith") == "JSmith", sh("john smith")
    assert sh("batman") == "Batman", sh("batman")
    assert sh("") == "Cust", sh("")
    assert sh("!!!") == "Cust", sh("!!!")

    # 2. POST guard + JSON guard.
    resp = cerebro_core.generate_excel(make_req("GET", None))
    assert resp.status_code == 400, resp.status_code
    bad = cerebro_core.generate_excel(make_req("POST", "{bad json"))
    assert bad.status_code == 400, bad.status_code

    # 3. Full Excel generation with a patched IPN lookup (no DB, no HTTP).
    with mock.patch.object(
        cerebro_core, "get_ipn_for_comic_title", return_value=FAKE_IPN
    ):
        resp = cerebro_core.generate_excel(make_req("POST", make_payload()))
    assert resp.status_code == 200, f"status={resp.status_code} body={resp.content[:200]}"
    assert resp["Content-Type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "Filtered_Comic_Geeks_Orders.xlsx" in resp["Content-Disposition"]

    sheets = pd.read_excel(io.BytesIO(resp.content), sheet_name=None)
    names = list(sheets.keys())
    for expected in ["🌕 Lunar Orders", "🐧 Penguin Orders", "Arik (1)", "📋 All Assigned IPNs"]:
        assert expected in names, f"Missing sheet {expected!r} in {names}"
    # Everything resolved -> no Rejected sheet.
    assert "🚫 Rejected" not in names, names

    cust = sheets["Arik (1)"]
    ipn_col = [c for c in cust.columns if "IPN" in str(c)][0]
    row_ipn = str(cust.loc[cust["Comic Title"] == "Batman 1", ipn_col].iloc[0])
    assert row_ipn == f"Arik:{FAKE_IPN}", row_ipn

    titles = cust["Comic Title"].astype(str).tolist()
    assert any("Total (10% Discount Applied)" in t for t in titles), titles

    # 4. A customer with NO assigned IPNs lands in the TBD table, not the sheet.
    with mock.patch.object(
        cerebro_core, "get_ipn_for_comic_title", return_value="NO_IPN_ASSIGNED"
    ):
        resp2 = cerebro_core.generate_excel(make_req("POST", make_payload()))
    assert resp2.status_code == 200, resp2.status_code
    sheets2 = pd.read_excel(io.BytesIO(resp2.content), sheet_name=None)
    assert "Arik (1)" not in sheets2, list(sheets2.keys())
    assert "Arik (0,1)" in sheets2, list(sheets2.keys())
    assert "📋 All Assigned IPNs" not in sheets2, list(sheets2.keys())

    # 5. Items without an IPN land on the 🚫 Rejected sheet (Lunar + Penguin).
    reject_payload = {
        "parsedCustomers": {},
        "lunarOrders": {
            "L1": {"comic": "Batman 1", "publisher": "DC", "lunar": "L1",
                   "qty": 2, "price": 4.99, "focDate": "2026-01-01",
                   "customers": {"OG01": 2}},
            "L2": {"comic": "Robin 1", "publisher": "DC", "lunar": "L2",
                   "qty": 1, "price": 3.99, "focDate": "2026-01-01",
                   "customers": {"OG01": 1}},
        },
        "penguinOrders": {
            "U1": {"comic": "Book A", "publisher": "PRH", "upc": "9780000000001",
                   "qty": 1, "price": 9.99, "focDate": "",
                   "customers": {"OG01": 1}},
        },
    }

    def fake_lookup(title, cache=None):
        return FAKE_IPN if title == "Robin 1" else "NO_IPN_ASSIGNED"

    with mock.patch.object(
        cerebro_core, "get_ipn_for_comic_title", side_effect=fake_lookup
    ):
        resp3 = cerebro_core.generate_excel(make_req("POST", reject_payload))
    assert resp3.status_code == 200, resp3.status_code
    sheets3 = pd.read_excel(io.BytesIO(resp3.content), sheet_name=None)
    names3 = list(sheets3.keys())
    assert "🚫 Rejected" in names3, names3
    rej = sheets3["🚫 Rejected"]
    rej_titles = rej["Comic Title"].astype(str).tolist()
    assert sorted(rej_titles) == ["Batman 1", "Book A"], rej_titles
    batman_row = rej.loc[rej["Comic Title"] == "Batman 1"].iloc[0]
    assert str(batman_row["Lunar Code / UPC"]) == "L1"
    assert str(batman_row["Customer Name(s)"]) == "OG01"
    book_row = rej.loc[rej["Comic Title"] == "Book A"].iloc[0]
    assert str(book_row["Code Type"]) == "UPC / ISBN"

    print("OK: test_cerebro_code")


if __name__ == "__main__":
    main()
