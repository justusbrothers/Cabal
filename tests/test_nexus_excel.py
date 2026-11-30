"""4.3 smoke: nexus download_excel (0.1) — no DB, no HTTP server."""
import io
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
import django

django.setup()

import pandas as pd
from cabal.apps.nexus.excel import download_excel


class Req:
    method = "GET"

    def __init__(self, session):
        self.session = session


def main():
    assert download_excel(Req({})).status_code == 400

    df = pd.DataFrame({"UPC": ["123", "456", "789"], "Retail": ["9.99", None, ""]})
    df_json = df.to_json(orient="split")

    r = download_excel(Req({"lunar_data_frame": df_json, "file_suffix": "ACME"}))
    assert r.status_code == 200
    assert r["Content-Disposition"] == (
        'attachment; filename="Distributor_Shipment_Cleaned-ACME.xlsx"'
    )
    assert "spreadsheetml" in r["Content-Type"]
    book = pd.ExcelFile(io.BytesIO(r.content))
    assert set(book.sheet_names) == {"To Add", "With Errors", "To Import", "Done"}
    assert len(book.parse("To Add")) == 1
    assert len(book.parse("With Errors")) == 2
    assert book.parse("To Import").empty and book.parse("Done").empty

    r = download_excel(Req({"lunar_data_frame": df_json}))
    assert 'filename="Distributor_Shipment_Cleaned.xlsx"' in r["Content-Disposition"]


main()
print("test_nexus_excel OK")
