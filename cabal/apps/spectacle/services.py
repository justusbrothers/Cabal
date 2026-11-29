# /plugins/Cabal/cabal/apps/spectacle/services.py

import logging
import math
import re
import unicodedata

logger = logging.getLogger("Spectacle")


def strip_html(text: str) -> str:
    """Convert HTML to clean text while preserving <p> and <br> formatting."""
    if not text:
        return ""

    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<.*?>", "", text, flags=re.DOTALL)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    text = re.sub(r"&quot;", '"', text)
    text = re.sub(r"&#39;", "'", text)
    text = re.sub(r"&[a-zA-Z0-9#]+;", " ", text)
    text = re.sub(r"\n\s*\n", "\n\n", text)
    text = re.sub(r" +", " ", text)

    return text.strip()


def shorten_series_name(name, max_len=14):
    return "".join(c for c in name.upper() if c.isalnum())[:max_len]


def clean_text_encoding(text: str) -> str:
    """Fixes character encoding corruptions (Mojibake) and normalizes character casing."""
    if not text:
        return ""

    try:
        text = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass

    text = unicodedata.normalize("NFC", text)

    words = text.split()
    cleaned_words = [
        w.capitalize() if w.isupper() or any(c.isupper() for c in w[1:]) else w
        for w in words
    ]

    return " ".join(cleaned_words)


def normalize_publisher_name(name: str) -> str:
    if not name:
        return ""

    name = name.strip().lower()

    for suffix in [
        "entertainment",
        "publishing",
        "comics",
        "group",
        "inc",
        "llc",
    ]:
        name = name.replace(suffix, "").strip()

    return " ".join(name.split())


def clean_price_string(raw_price) -> str:
    """Converts raw price inputs (Decimal, float, symbols) to a standard string."""
    if raw_price is None:
        return ""

    price_str = str(raw_price).strip()
    price_str = re.sub(r"[^\d\.]", "", price_str)
    return price_str


def build_ipn(
    pub_code: str,
    base_ipn_slug: str,
    issue_number,
    volume,
    variant_char: str = "",
    is_trade: bool = False,
) -> str:
    logger.info("Spectacle.services.build_ipn -> pub_code: %s", pub_code)
    logger.info("Spectacle.services.build_ipn -> base_ipn_slug: %s", base_ipn_slug)
    logger.info("Spectacle.services.build_ipn -> issue_number: %s", issue_number)
    logger.info("Spectacle.services.build_ipn -> volume: %s", volume)
    logger.info("Spectacle.services.build_ipn -> variant_char: %s", variant_char)
    # logger.info("Spectacle.services.build_ipn -> is_trade: %s", is_trade)

    """Generates standard IPN string."""
    issue_slug = str(issue_number).zfill(3)
    suffix = variant_char.upper() if variant_char else ""

    if is_trade:
        volume_slug = str(volume).zfill(3)
        cleaned_ipn_slug = re.sub(
            r"[-_]?(?:volume|vol)\b[-_]?\d*", "", base_ipn_slug, flags=re.IGNORECASE
        )
        cleaned_ipn_slug = cleaned_ipn_slug.strip("-_")

        return f"TPB_{pub_code}_{cleaned_ipn_slug}-{volume_slug}"

    if volume and str(volume) != "1":
        return f"CB_{pub_code}_{base_ipn_slug}_V{volume}-{issue_slug}{suffix}"

    return f"CB_{pub_code}_{base_ipn_slug}-{issue_slug}{suffix}"


def safe_ceil_price(price_str) -> str:
    if not price_str:
        return ""

    try:
        return str(math.ceil(float(price_str)))
    except (ValueError, TypeError):
        return ""


def get_val(obj, attr, default=None):
    """Safely extracts attributes from objects or keys from dictionaries."""
    if obj is None:
        return default

    if isinstance(obj, dict):
        return obj.get(attr, default)

    return getattr(obj, attr, default)


def extract_variant_char(raw_variant: str, upc: str = "", fallback_idx: int = 0) -> str:
    """
    Extracts single letter character for variant IPNs.
    Priority:
    1. String matching ('Cover B', 'Variant C', etc.)
    2. Barcode 16th digit (1=A/Standard, 2=B, 3=C, 4=D, 5=E, 6=F, 7=G)
    3. Fallback index mapping
    """
    if raw_variant:
        clean_lower = raw_variant.lower().strip()

        if clean_lower in [
            "a",
            "cover a",
            "standard",
            "none",
            "",
        ] or clean_lower.endswith(" cover a"):
            return ""

        # Explicit 'Cover B' / 'Variant C' matches in text
        cover_match = re.search(
            r"(?:cover|variant)\s*([a-zA-Z])(?![a-zA-WY-Z])",
            raw_variant,
            re.IGNORECASE,
        )
        if cover_match:
            char = cover_match.group(1).upper()
            return char if char != "A" else ""

        # Standalone starting letter (e.g. "B - J. Scott Campbell")
        start_match = re.search(r"^([a-zA-Z])\b", raw_variant.strip())
        if start_match:
            char = start_match.group(1).upper()
            return char if char != "A" else ""

    # Parse 16th digit from 17-digit barcode (1=A, 2=B, 3=C, 4=D, 5=E, 6=F, 7=G)
    clean_upc = "".join(c for c in str(upc) if c.isdigit())
    if len(clean_upc) >= 16:
        cover_digit = int(clean_upc[15])
        if cover_digit > 1:
            return chr(64 + cover_digit)  # 2->B, 3->C, 4->D, 5->E, 6->F, 7->G
        elif cover_digit == 1:
            return ""

    # Fallback index mapping
    if fallback_idx > 0:
        return chr(66 + (fallback_idx - 1)) if fallback_idx <= 25 else "VAR"

    return ""
