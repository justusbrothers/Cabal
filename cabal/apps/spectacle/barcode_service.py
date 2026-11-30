# /plugins/Cabal/cabal/apps/spectacle/barcode_service.py

import logging

from cabal.utils.constants import BARCODE_VENDOR_SUFFIX

logger = logging.getLogger("Spectacle")


def process_barcode(raw_barcode: str) -> tuple[str, str, str]:
    """
    Cleans raw barcode digits, checks length/validity, and normalizes
    17+ digit barcodes to standard base UPCs.

    Returns:
        (original_barcode, standard_barcode, target_upc)
    """
    barcode = "".join(c for c in str(raw_barcode) if c.isdigit())
    original_barcode = barcode
    standard_barcode = original_barcode

    if len(original_barcode) >= 17:
        standard_barcode = (
            original_barcode[: -len(BARCODE_VENDOR_SUFFIX)] + BARCODE_VENDOR_SUFFIX
        )
        logger.debug(
            "Spectacle: Normalized 17+ digit barcode to standard base UPC: %s",
            standard_barcode,
        )

    target_upc = standard_barcode if standard_barcode else original_barcode
    return original_barcode, standard_barcode, target_upc
