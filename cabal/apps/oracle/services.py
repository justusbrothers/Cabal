# /plugins/Cabal/cabal/apps/oracle/services.py

import re

from django.db.models import Q
from part.models import Part

try:
    from common.models import Parameter
except ImportError:
    try:
        from part.models import Parameter
    except ImportError:
        Parameter = None


def extract_title_and_cover(raw_title: str) -> tuple[str, str | None]:
    """
    Splits a title into base issue name and cover designation, stripping out
    dashes, colons, and artist details.

    Example:
    'Spawn '77 #2 Cover B Shawn Crystal Variant'
    -> base: 'Spawn '77 #2', cover: 'Cover B'
    """
    clean = raw_title.strip()

    # Match Cover designation (e.g., Cover A, Cover B, Cover 1:25)
    match = re.search(r"^(.*?)(?:[\s\-:]+)(Cover\s+[A-Za-z0-9]+)", clean, re.IGNORECASE)
    if match:
        base_title = match.group(1).strip()
        cover_deg = match.group(2).strip()
        return base_title, cover_deg

    return clean, None


def lookup_ipns_by_comic_names(comic_names: list[str]) -> list[dict]:
    """
    Scans InvenTree parts against a list of comic titles/names.
    Handles punctuation differences like dashes, colons, and extra variant text.
    """
    if not isinstance(comic_names, list) or not comic_names:
        return []

    results = []
    seen_part_ids = set()

    for name in comic_names:
        raw_name = str(name).strip()
        if not raw_name:
            continue

        base_title, cover_designation = extract_title_and_cover(raw_name)

        if cover_designation:
            # Query for both base title AND cover designation, allowing optional dashes/colons in between
            parts = Part.objects.filter(
                Q(name__icontains=base_title) & Q(name__icontains=cover_designation)
            )
        else:
            # No cover specified: Target exact match or Cover A while excluding B/C/D/Variant
            parts = Part.objects.filter(name__iexact=base_title)

            if not parts.exists():
                parts = Part.objects.filter(
                    Q(name__iexact=f"{base_title} Cover A")
                    | Q(name__iexact=f"{base_title} - Cover A")
                    | Q(name__icontains=base_title)
                ).exclude(
                    Q(name__icontains="Cover B")
                    | Q(name__icontains="Cover C")
                    | Q(name__icontains="Cover D")
                    | Q(name__icontains="Cover E")
                    | Q(name__icontains="Variant")
                )

                # Safety fallback
                if not parts.exists():
                    parts = Part.objects.filter(name__icontains=base_title)

        # Process matched parts
        for part in parts:
            if part.pk in seen_part_ids:
                continue
            seen_part_ids.add(part.pk)

            ipn_val = getattr(part, "IPN", None) or getattr(part, "ipn", None)

            if not ipn_val and Parameter is not None:
                try:
                    param = Parameter.objects.filter(
                        part=part, template__name__icontains="IPN"
                    ).first()
                    if param:
                        ipn_val = param.data
                except Exception:
                    pass

            results.append({
                "id": part.pk,
                "name": part.name,
                "ipn": ipn_val if ipn_val else "NO_IPN_ASSIGNED",
                "description": getattr(part, "description", ""),
            })

    return results
