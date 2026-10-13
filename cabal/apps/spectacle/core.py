# /plugins/Cabal/cabal/apps/spectacle/core.py

import logging
import traceback
from pathlib import Path

from django.core.cache import cache
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .barcode_service import process_barcode
from .google_books_service import fetch_issue_via_google_books  # <-- NEW IMPORT
from .metron_service import fetch_issue_via_direct_rest
from .mokkari_service import MOKKARI_AVAILABLE, fetch_issue_via_mokkari
from .processor import process_comic_issue_data

logger = logging.getLogger("Spectacle")
logger.propagate = False


if not logger.handlers:
    log_file = Path(__file__).parent / "spectacle.log"
    file_handler = logging.FileHandler(log_file)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)


class Spectacle(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            raw_barcode = request.data.get("barcode", "")
            metron_id = request.data.get("metron_id", "")

            logger.debug(
                "Spectacle POST received -> raw barcode: '%s', metron_id: '%s'",
                raw_barcode,
                metron_id,
            )

            if not raw_barcode and not metron_id:
                logger.warning(
                    "Spectacle: Request rejected -> Missing both barcode and metron_id"
                )
                return Response(
                    {
                        "success": False,
                        "message": "Provide a valid barcode or Metron ID.",
                    },
                    status=400,
                )

            digits_only = "".join(c for c in str(raw_barcode) if c.isdigit())

            if digits_only and len(digits_only) < 12 and not metron_id:
                logger.warning(
                    "Spectacle: Request rejected -> Invalid barcode length (%s digits)",
                    len(digits_only),
                )
                return Response(
                    {"success": False, "message": "Invalid barcode length"}, status=400
                )

            original_barcode, standard_barcode, target_upc = process_barcode(
                raw_barcode
            )

            cache_key = f"base_issue_data_{standard_barcode}"
            cached_data = cache.get(cache_key)

            full_anchor = None
            all_issue_variants = []
            issue_id = None

            if cached_data:
                logger.info("Spectacle: Cache HIT for base UPC %s", standard_barcode)

                full_anchor = cached_data.get("full_anchor")
                all_issue_variants = cached_data.get("variants", [])
                issue_id = full_anchor.get("id") if full_anchor else None
            else:
                logger.info(
                    "Spectacle: Cache MISS for base UPC %s, fetching from API",
                    standard_barcode,
                )

                # --- 1. CHECK FOR TRADE PAPERBACK PREFIX (978 / 979) ---
                if digits_only.startswith(("978", "979")):
                    logger.info(
                        "Spectacle: Detected Trade Paperback ISBN prefix (978/979) for barcode %s, querying Google Books",
                        digits_only,
                    )
                    full_anchor, all_issue_variants, issue_id = (
                        fetch_issue_via_google_books(digits_only)
                    )

                # --- 2. FALLBACK / STANDARD PERIODICAL COMIC LOOKUPS ---
                if not issue_id and MOKKARI_AVAILABLE:
                    try:
                        full_anchor, all_issue_variants, issue_id = (
                            fetch_issue_via_mokkari(target_upc, original_barcode)
                        )
                    except Exception as mk_err:
                        logger.exception(
                            "Mokkari lookup failed, falling back to direct REST: %s",
                            mk_err,
                        )
                        issue_id = None
                        full_anchor = None
                        all_issue_variants = []

                if not issue_id:
                    try:
                        full_anchor, all_issue_variants, issue_id = (
                            fetch_issue_via_direct_rest(target_upc)
                        )
                    except ValueError:
                        logger.error(
                            "Spectacle: Environment variables METRON_USER or METRON_PASS are missing!"
                        )
                        return Response(
                            {"success": False, "message": "Metron credentials missing"},
                            status=500,
                        )

                if full_anchor:
                    cache.set(
                        cache_key,
                        {"full_anchor": full_anchor, "variants": all_issue_variants},
                        timeout=120,
                    )
                    logger.debug(
                        "Spectacle: Cached base issue data for key: %s", cache_key
                    )

            if not issue_id or not full_anchor:
                logger.warning(
                    "Spectacle: No issue records found for targeted barcode: %s",
                    target_upc,
                )

                return Response(
                    {
                        "success": False,
                        "message": "No issue records found for targeted barcode",
                    },
                    status=404,
                )

            comic_data, variants_list = process_comic_issue_data(
                full_anchor, all_issue_variants, original_barcode, standard_barcode
            )

            logger.info(
                "Spectacle: Successfully processed request for %s (IPN: %s)",
                comic_data.get("title"),
                comic_data.get("ipn_proposed"),
            )

            return Response(
                {"success": True, "comic_data": comic_data, "variants": variants_list},
                status=200,
            )

        except Exception as e:
            logger.exception(
                "Spectacle: Unhandled exception during POST request processing: %s",
                str(e),
            )
            return Response(
                {
                    "success": False,
                    "message": f"Internal Server Error: {str(e)}",
                    "trace": traceback.format_exc(),
                },
                status=500,
            )
