# cabal/utils/text_sanitizer.py

import logging
import re
import unicodedata

logger = logging.getLogger("inventree")


def fix_word_case(match):
    w = match.group(0)

    # Keep short acronyms intact (e.g., "IPN", "UPC", "DC")
    if w.isupper() and len(w) <= 3:
        return w
    return w[0].upper() + w[1:].lower()


def clean_text(text: str, ascii_only: bool = False) -> str:
    """Global helper to replace corrupted symbols, fix character encoding
    gl glitches via explicit mapping, and normalize titles across all Cabal tools.
    """
    if not text or not isinstance(text, str):
        return text if text is not None else ""

    # 1. Normalize Unicode (NFC joins base characters + accents consistently)
    text = unicodedata.normalize("NFC", text)

    # 2. Specific known corruptions and symbol replacements
    known_replacements = {
        # Garbled Mojibake strings
        "Å ejiÄ‡": "Sejic",
        "SebastiĂ¡n": "Sebastian",
        "BjĂ¶rn": "Bjorn",
        "FornĂ©s": "Fornes",
        # Standard accented / special character mappings & Creator names
        # "Balám": "Balam",
        # "Benoît": "Benoit",
        # "Björn": "Björn",
        # "Fernández": "Fernandez",
        # "Kivelä": "Kivela",
        # "Kudrański": "Kudranski",
        # "López": "Lopez",
        # "Martín": "Martin",
        # "Ribić": "Ribic",
        # "Sebastián": "Sebastian",
        # "Šejić": "Sejic",
        # "šEji■": "Sejic",
        # Punctuation & symbols
        "—": "&mdash;",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "■": "",
    }

    for bad_str, good_str in known_replacements.items():
        text = text.replace(bad_str, good_str)

    # 3. Ensure proper spacing around ellipses if attached directly to words (e.g., "find…until" -> "find… until")
    text = re.sub(r"([a-zA-Z])…([a-zA-Z])", r"\1… \2", text)

    # 4. Optional: Strip any remaining accents if ascii_only is requested
    if ascii_only:
        nfkd_form = unicodedata.normalize("NFKD", text)
        text = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
        text = text.encode("ascii", "ignore").decode("utf-8")

    # 5. Clean up redundant whitespace
    return re.sub(r"\s+", " ", text).strip()


def normalize_title_trailing_the(title: str) -> str:
    """Ensures 'The' is moved from the front of the series name to right before issue numbers
    or cover/variant descriptions.

    Examples:
        'The Walking Dead #1 - Cover B' -> 'Walking Dead, The #1 - Cover B'
        'The Batman #50'                -> 'Batman, The #50'
        'The Avengers'                  -> 'Avengers, The'
    """
    if not title:
        return ""

    # Match 'The <Series Name>' followed by '#', 'Vol.', '-', or end of string
    title_pattern = re.compile(
        r"^The\s+(.+?)(\s*(?:#|Vol\.|-|\bCover\b).*|$)", re.IGNORECASE
    )

    if title_pattern.search(title):
        title = title_pattern.sub(r"\1, The\2", title)

    # Clean up spacing around commas and extra spaces
    title = re.sub(r"\s*,\s*", ", ", title)
    title = re.sub(r"\s+", " ", title)

    return title.strip()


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
