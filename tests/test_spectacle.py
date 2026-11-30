"""Spectacle pure-helper unit tests — no DB, no Django models required."""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
import django

django.setup()

from cabal.apps.spectacle import services


def main():
    # shorten_series_name
    assert services.shorten_series_name("THE AMAZING SPIDER-MAN", 14) == (
        "THEAMAZINGSPID"
    )

    # clean_text_encoding
    assert services.clean_text_encoding("") == ""
    assert services.clean_text_encoding("hello WORLD") == "hello World"

    # normalize_publisher_name
    assert services.normalize_publisher_name("  Image Comics LLC ") == "image"

    # clean_price_string
    assert services.clean_price_string("$1,299.99") == "1299.99"
    assert services.clean_price_string(None) == ""

    # build_ipn
    assert services.build_ipn("IMG", "ROOKEXODUS", 5, 1) == "CB_IMG_ROOKEXODUS-005"
    assert services.build_ipn("IMG", "ROOKEXODUS", 5, 2) == "CB_IMG_ROOKEXODUS_V2-005"
    assert services.build_ipn("IMG", "ROOKEXODUS", 1, 1, "B") == (
        "CB_IMG_ROOKEXODUS-001B"
    )
    assert services.build_ipn("IMG", "ROOKEXODUS", 1, 1, is_trade=True) == (
        "TPB_IMG_ROOKEXODUS-001"
    )

    # safe_ceil_price
    assert services.safe_ceil_price("3.1") == "4"
    assert services.safe_ceil_price("") == ""
    assert services.safe_ceil_price("abc") == ""

    # get_val
    assert services.get_val({"a": 1}, "a") == 1
    assert services.get_val(None, "a", "d") == "d"

    # extract_variant_char
    assert services.extract_variant_char("cover B") == "B"
    assert services.extract_variant_char("standard") == ""
    assert services.extract_variant_char("B") == "B"
    assert services.extract_variant_char("", "1234567890123453") == "C"
    assert services.extract_variant_char("", "1234567890123451") == ""
    assert services.extract_variant_char("", "", 1) == "B"
    assert services.extract_variant_char("", "", 2) == "C"
    assert services.extract_variant_char("", "", 25) == "Z"
    assert services.extract_variant_char("", "", 26) == "VAR"


main()
print("test_spectacle OK")
