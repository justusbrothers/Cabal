# /plugins/cabal/apps/spectacle/core.py

import logging
import traceback
from pathlib import Path

from django.core.cache import cache
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .barcode_service import process_barcode
from .comicvine_service import fetch_comicvine_variants
from .google_books_service import fetch_issue_via_google_books
from .metron_service import fetch_issue_via_direct_rest
from .mokkari_service import MOKKARI_AVAILABLE, fetch_issue_via_mokkari
from .processor import process_comic_issue_data

try:
    from mokkari.exceptions import RateLimitError as MokkariRateLimitError
except ImportError:
    MokkariRateLimitError = None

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

# Route Mokkari HTTP request logs into spectacle.log
for lib_logger_name in ("mokkari", "httpx", "httpcore"):
    lib_logger = logging.getLogger(lib_logger_name)
    lib_logger.setLevel(logging.DEBUG)
    lib_logger.propagate = False
    if logger.handlers and not lib_logger.handlers:
        lib_logger.addHandler(logger.handlers[0])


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

            is_trade = False
            digits_only = "".join(c for c in str(raw_barcode) if c.isdigit())

            if digits_only.startswith(("978", "979")):
                is_trade = True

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

            # Keep full 13 digits for 978/979 ISBNs in case process_barcode truncated to 12
            if is_trade and len(digits_only) >= 13:
                standard_barcode = digits_only[:13]
                target_upc = digits_only[:13]
                logger.info(
                    "Spectacle: Detected 13-digit ISBN trade paperback barcode: %s",
                    standard_barcode,
                )

            cache_key = f"base_issue_data_{standard_barcode}"
            miss_cache_key = f"base_issue_miss_{standard_barcode}"
            inflight_key = f"base_issue_inflight_{standard_barcode}"

            if cache.get(miss_cache_key):
                logger.info("Spectacle: Negative cache HIT for %s", standard_barcode)

                return Response(
                    {
                        "success": False,
                        "message": "No issue records found for targeted barcode",
                    },
                    status=404,
                )

            # cached_data = cache.get(cache_key)
            cached_data = []

            full_anchor = None
            all_issue_variants = []
            issue_id = None

            if cached_data:
                logger.info(
                    "Spectacle: Cache HIT for base UPC/ISBN %s", standard_barcode
                )

                full_anchor = cached_data.get("full_anchor")
                all_issue_variants = cached_data.get("variants", [])
                issue_id = full_anchor.get("id") if full_anchor else None
            else:
                if not cache.add(inflight_key, True, timeout=20):
                    logger.warning(
                        "Spectacle: Lookup already in progress for %s, rejecting duplicate request",
                        standard_barcode,
                    )

                    return Response(
                        {
                            "success": False,
                            "message": "Lookup already in progress for this barcode. Please wait a moment.",
                        },
                        status=429,
                    )

                try:
                    logger.info(
                        "Spectacle: Cache MISS for base UPC/ISBN %s, fetching from Metron",
                        standard_barcode,
                    )

                    # --- 1. CHECK FOR TRADE PAPERBACK PREFIX (978 / 979) ---
                    if digits_only.startswith(("978", "979")):
                        logger.info(
                            "Spectacle: Detected Trade Paperback ISBN prefix (978/979) for barcode %s, querying Google Books",
                            digits_only,
                        )

                        full_anchor, all_issue_variants, issue_id = (
                            fetch_issue_via_google_books(target_upc)
                        )

                    # --- 2. FALLBACK / STANDARD PERIODICAL COMIC LOOKUPS ---
                    elif MOKKARI_AVAILABLE:
                        try:
                            full_anchor, all_issue_variants, issue_id = (
                                fetch_issue_via_mokkari(target_upc, original_barcode)
                            )

                        except Exception as mk_err:
                            # Stop immediately on rate limit — do NOT fall back to direct REST
                            if (
                                MokkariRateLimitError
                                and isinstance(mk_err, MokkariRateLimitError)
                            ) or "rate limit" in str(mk_err).lower():
                                logger.warning(
                                    "Spectacle: Metron rate limit hit for %s: %s",
                                    target_upc,
                                    mk_err,
                                )
                                return Response(
                                    {
                                        "success": False,
                                        "message": "Metron rate limit reached (20 req/min). Wait a moment and retry.",
                                    },
                                    status=429,
                                )

                            logger.exception(
                                "Mokkari lookup failed, falling back to direct REST: %s",
                                mk_err,
                            )
                            issue_id = None
                            full_anchor = None
                            all_issue_variants = []

                    else:
                        # Only use direct REST when Mokkari is not installed
                        try:
                            full_anchor, all_issue_variants, issue_id = (
                                fetch_issue_via_direct_rest(target_upc)
                            )

                        except ValueError:
                            logger.error(
                                "Spectacle: Environment variables METRON_USER or METRON_PASS are missing!"
                            )
                            return Response(
                                {
                                    "success": False,
                                    "message": "Metron credentials missing",
                                },
                                status=500,
                            )

                    # --- 3. ENRICH MISSING ART OR METADATA VIA COMIC VINE (PERIODICALS ONLY) ---
                    scanned_digits = "".join(
                        c
                        for c in str(original_barcode or standard_barcode)
                        if c.isdigit()
                    )
                    known_upcs = {
                        "".join(c for c in str(v.get("upc") or "") if c.isdigit())
                        for v in all_issue_variants
                        if v.get("upc")
                    }

                    missing_scanned_cover = (
                        bool(scanned_digits) and scanned_digits not in known_upcs
                    )
                    missing_variant_fields = not all_issue_variants or any(
                        not v.get("image")
                        or "no-cover" in str(v.get("image")).lower()
                        or not v.get("name")
                        or not v.get("upc")
                        for v in all_issue_variants
                    )
                    missing_anchor_fields = bool(
                        full_anchor
                        and (
                            not full_anchor.get("image") or not full_anchor.get("desc")
                        )
                    )

                    if (
                        full_anchor
                        and not is_trade
                        and (
                            missing_scanned_cover
                            or missing_variant_fields
                            or missing_anchor_fields
                        )
                    ):
                        logger.info(
                            "Spectacle: Fetching ComicVine Variant Enhancements (missing_scanned=%s, missing_fields=%s, missing_anchor=%s)",
                            missing_scanned_cover,
                            missing_variant_fields,
                            missing_anchor_fields,
                        )

                        all_issue_variants = fetch_comicvine_variants(
                            full_anchor, all_issue_variants, standard_barcode, is_trade
                        )

                        logger.info(
                            "Spectacle: Fetched ComicVine Variant Enhancements -> count: %d",
                            len(all_issue_variants),
                        )

                    if full_anchor:
                        cache.set(
                            cache_key,
                            {
                                "full_anchor": full_anchor,
                                "variants": all_issue_variants,
                            },
                            timeout=3600,
                        )

                        logger.info(
                            "Spectacle: Successfully cached issue data for %s (ID: %s)",
                            standard_barcode,
                            issue_id,
                        )
                    else:
                        # Prevent rapid retry loops on missing barcodes
                        cache.set(miss_cache_key, True, timeout=60)

                        logger.warning(
                            "Spectacle: Set negative cache (miss) for %s for 60 seconds",
                            standard_barcode,
                        )
                finally:
                    cache.delete(inflight_key)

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
                full_anchor,
                all_issue_variants,
                original_barcode,
                standard_barcode,
                is_trade,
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
