"""Vanguard pure-helper tests: formatting parsing, listings tiers 2-5, pricing early returns."""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "InvenTree.settings")
import django

django.setup()

from cabal.apps.vanguard import listings, pricing
from cabal.apps.vanguard.formatting import FormattingMixin
from cabal.apps.vanguard.listings import ListingsMixin
from cabal.apps.vanguard.pricing import PricingMixin


def main():
    # Skip DB lookups; force the regex / early-return tiers.
    listings.Part = None
    pricing.Part = None

    # formatting: pack IPN + cover extraction
    assert FormattingMixin.get_cover_a_ipn("THEPATRON-001-PACKAB") == "THEPATRON-001"
    assert FormattingMixin.extract_covers_from_text("COVER A") == [(1, "A")]
    assert FormattingMixin.extract_covers_from_text("COVER A VARIANT B") == (
        [(1, "A"), (1, "B")]
    )
    assert FormattingMixin.extract_covers_from_text("THEPATRON-001-PACKAB") == (
        [(1, "A"), (1, "B")]
    )
    assert FormattingMixin.extract_covers_from_text("COVER A X2") == [(2, "A")]

    # formatting: pack entry parsing
    assert FormattingMixin.parse_pack_entry("") is None
    entry = FormattingMixin.parse_pack_entry("THEPATRON-001-PACKAB-x2")
    assert entry["IPN"] == "THEPATRON-001-PACKAB"
    assert entry["Title"] == "Thepatron #1 Variant Pack"
    assert entry["Description"] == "THEPATRON-001-PACKAB"
    assert entry["quantity"] == 2
    assert entry["is_pack"] is True
    assert entry["components"] == ["2x Thepatron #1", "2x Thepatron #1 Cover B"]

    # formatting: customer sub pulls
    pulls = FormattingMixin.parse_sub_pulls_by_customer(
        "arik: THEPATRON-001\nplain line"
    )
    assert pulls == {
        "Arik": ["Thepatron #1"],
        "General Pulls": ["Plain Line"],
    }

    # formatting: textarea + item data helpers
    assert FormattingMixin.parse_textarea_input("") == []
    assert FormattingMixin.parse_textarea_input("a\n\nb ") == ["a", "b"]
    assert FormattingMixin.get_item_data({"Title": "T", "IPN": "I"}) == (
        ("T", "I", False)
    )
    assert FormattingMixin.get_pack_components({"components": ["c"]}) == ["c"]
    assert FormattingMixin.get_pack_components({}) == []

    # listings: regex tiers (Part = None)
    assert ListingsMixin.get_inventree_part_name("THEPATRON-001-PACKAB") == (
        "Thepatron #1 Variant Pack (Covers A, B)"
    )
    assert ListingsMixin.get_inventree_part_name("THEPATRON-001") == "Thepatron #1"
    assert ListingsMixin.get_inventree_part_name("THEPATRON-001B") == (
        "Thepatron #1 Cover B"
    )
    assert ListingsMixin.get_inventree_part_name("CB_IMG_GEIGER_V2_PACK-024") == (
        "Geiger V2 #24 Variant Pack"
    )
    assert ListingsMixin.get_inventree_part_name("CB_IMG_ROOKEXODUS") == "Rookexodus"
    assert ListingsMixin.get_ipns_by_param_date("x") == []
    assert ListingsMixin.recommend_packs_from_ipns(["A"]) == []

    # pricing: early returns (Part = None)
    assert PricingMixin.get_book_price("X") == 0.0
    assert PricingMixin.get_book_price("") == 0.0
    assert PricingMixin.calculate_sub_totals(None) == {
        "breakdown": {},
        "customer_totals": {},
        "grand_total": 0.0,
    }
    items = [
        {
            "customer": "Arik",
            "ipn": "IPN1",
            "title": "T",
            "pricing": {"retail_price": 3.5},
        }
    ]
    result = PricingMixin.calculate_sub_totals(items)
    assert result["grand_total"] == 3.5
    assert result["customer_totals"]["Arik"] == 3.5


main()
print("test_vanguard_pure OK")
