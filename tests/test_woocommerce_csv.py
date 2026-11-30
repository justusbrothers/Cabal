"""Smoke test for the syncroth WooCommerce CSV exporter.

Plain script (no Django test runner — the test DB would hit prod Postgres).
Exercises build_woocommerce_data_file with a fake part:
  - exact 20-column header (ID ... Images)
  - 27-cell data rows (19 standard cols + 8 image cells under "Images")
  - stock flip: yes/1 vs no/0 via _override_qty
  - price in BOTH Sale and Regular price columns
  - parameter defaults when a fake part has no real parameters

build_woocommerce_data_file(items) returns the CSV as a plain string.
Rows are parsed with the csv module (the Description cell can contain
commas — e.g. the reformatted "[In Stock: Jan 1, 2026]" date).
"""

import csv
import io
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
sys.path.insert(0, "/home/b/Sites/justusbrothers.shop/Cabal")

import django  # noqa: E402

django.setup()

from cabal.apps.syncroth.parsers import build_woocommerce_data_file  # noqa: E402

EXPECTED_HEADER = [
    "ID",
    "Type",
    "SKU",
    "Name",
    "Published",
    "Is featured?",
    "Visibility in catalog",
    "Short description",
    "Description",
    "In stock?",
    "Stock",
    "Sold individually?",
    "Allow customer reviews?",
    "Purchase note",
    "Sale price",
    "Regular price",
    "Categories",
    "Tags",
    "Shipping class",
    "Images",
]


class FakePart:
    def __init__(self):
        self.pk = 999
        self.IPN = "IPN-FAKE-1"
        self.name = "Batman 1"
        self.description = "Fake description [In Stock: 2026-01-01]"
        self.image = None

    def get_price(self, qty):
        return 12.5


def make_csv(part):
    return build_woocommerce_data_file([part])


def parse(csv_text):
    rows = list(csv.reader(io.StringIO(csv_text)))
    return rows[0], rows[1]


def main():
    part = FakePart()

    # 1. Header is exactly the expected 20 columns.
    header, row = parse(make_csv(part))
    assert header == EXPECTED_HEADER, f"Header mismatch:\n{header}"

    # 2. Data row is 28 cells (19 standard + 8 image).
    assert len(row) == 27, f"Expected 27 cells, got {len(row)}: {row}"

    # 3. Core columns land in the right places.
    assert row[0] == "999", row[0]
    assert row[1] == "simple", row[1]
    assert row[2] == "IPN-FAKE-1", row[2]
    assert row[3] == "Batman 1", row[3]
    assert row[4] == "Published", row[4]
    assert row[9] == "yes", f"In stock?: {row[9]}"
    assert row[10] == "1", f"Stock: {row[10]}"
    assert row[14] == "12.5", f"Sale price: {row[14]}"
    assert row[15] == "12.5", f"Regular price: {row[15]}"

    # 4. Parameter defaults kick in for a fake part.
    assert row[16] == "Comics & Manga", f"Category col: {row[16]}"
    assert row[17] == "Modern Comics", f"Age col: {row[17]}"

    # 5. Zero stock flips In stock? to no.
    part._override_qty = 0
    _, row0 = parse(make_csv(part))
    assert row0[9] == "no", f"In stock?: {row0[9]}"
    assert row0[10] == "0", f"Stock: {row0[10]}"

    print("OK: test_woocommerce_csv")


if __name__ == "__main__":
    main()
