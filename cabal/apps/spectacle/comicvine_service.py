# /plugins/cabal/apps/spectacle/comicvine_service.py

import json
import logging
import os
import re
import urllib.parse
import urllib.request

from django.core.cache import cache

logger = logging.getLogger("Spectacle")

COMICVINE_BASE_URL = "https://comicvine.gamespot.com/api"
USER_AGENT = "SpectacleInvenTreePlugin/1.0"


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(title or "").lower())


def _clean_series_name(name: str) -> str:
    """Strip common collected-edition markers from a series name."""
    if not name:
        return ""

    cleaned = re.sub(
        r"\b(?:volume|vol\.?|tpb|trade|hc|hardcover)\b.*$",
        "",
        name,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"[-_:]\s*(?:vol\.?|volume|\d+).*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned.strip("-_: ")


def _extract_cover_letter(text: str) -> str:
    if not text:
        return ""

    match = re.search(
        r"\b(?:variant\s+)?cover\s+([a-z])\b",
        str(text),
        re.IGNORECASE,
    )
    return match.group(1).upper() if match else ""


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""

    text = re.sub(r"<[^>]+>", " ", str(raw_html))
    return re.sub(r"\s+", " ", text).strip()


def _cv_get_json(endpoint: str, params: dict) -> dict:
    query_string = urllib.parse.urlencode(params)
    url = f"{COMICVINE_BASE_URL}/{endpoint}/?{query_string}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    with urllib.request.urlopen(request, timeout=10.0) as response:
        return json.loads(response.read().decode("utf-8"))


def _select_volume(results: list, series_name: str, target_year: str) -> dict | None:
    """Choose a volume only when its name is a credible match."""
    target_name = _normalize_title(series_name)
    candidates = []

    for volume in results:
        name = volume.get("name") or ""
        normalized_name = _normalize_title(name)

        if not normalized_name or not target_name:
            continue

        # Avoid selecting a similarly named but unrelated series.
        if normalized_name != target_name:
            continue

        start_year = str(volume.get("start_year") or "")
        year_score = 0

        if target_year and start_year:
            try:
                year_score = -abs(int(target_year) - int(start_year))
            except ValueError:
                pass

        try:
            issue_count = int(volume.get("count_of_issues") or 0)
        except (TypeError, ValueError):
            issue_count = 0

        candidates.append((year_score, issue_count, volume))

    if not candidates:
        return None

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)

    # If the best candidates are indistinguishable by year and issue count,
    # don't guess which volume is correct.
    if len(candidates) > 1 and candidates[0][:2] == candidates[1][:2]:
        return None

    return candidates[0][2]


def fetch_comicvine_variants(
    full_anchor: dict,
    existing_variants: list,
    standard_barcode: str,
    is_trade: bool = False,
) -> list:
    """
    Enrich missing cover images and anchor metadata from Comic Vine.

    Comic Vine does not provide a verified UPC for each associated image here,
    so this function never generates or assigns UPCs.
    """
    if not full_anchor:
        return existing_variants

    api_key = os.environ.get("COMICVINE_API_KEY", "").strip()
    if not api_key:
        logger.debug(
            "Spectacle: COMICVINE_API_KEY not set, skipping variant enrichment."
        )
        return existing_variants

    series_info = full_anchor.get("series") or {}
    raw_series_name = series_info.get("name") or full_anchor.get("title") or ""
    series_name = _clean_series_name(raw_series_name) or raw_series_name
    issue_number = str(full_anchor.get("number") or "").strip()
    cover_date = str(full_anchor.get("cover_date") or "")
    target_year = cover_date[:4] if len(cover_date) >= 4 else ""

    if not series_name or not issue_number:
        return existing_variants

    cache_key = (
        f"cv_volume_id_{_normalize_title(series_name)}_{target_year or 'unknown'}"
    )

    try:
        volume_id = cache.get(cache_key)

        if not volume_id:
            volume_data = _cv_get_json(
                "volumes",
                {
                    "api_key": api_key,
                    "format": "json",
                    "filter": f"name:{series_name}",
                    "field_list": "id,name,start_year,publisher,count_of_issues",
                },
            )
            volume = _select_volume(
                volume_data.get("results") or [],
                series_name,
                target_year,
            )

            if not volume:
                logger.info(
                    "Spectacle: Comic Vine found no unambiguous volume for '%s'",
                    series_name,
                )
                return existing_variants

            volume_id = volume.get("id")
            if not volume_id:
                return existing_variants

            cache.set(cache_key, volume_id, timeout=604800)

        issue_data = _cv_get_json(
            "issues",
            {
                "api_key": api_key,
                "format": "json",
                "filter": f"volume:{volume_id},issue_number:{issue_number}",
                "field_list": (
                    "id,issue_number,name,description,cover_date,image,"
                    "associated_images,site_detail_url"
                ),
            },
        )

        issues = issue_data.get("results") or []

        # Don't use the first result blindly; require an exact issue-number match.
        matching_issues = [
            issue
            for issue in issues
            if str(issue.get("issue_number") or "").strip() == issue_number
        ]

        if len(matching_issues) != 1:
            logger.info(
                "Spectacle: Comic Vine issue match was missing or ambiguous for %s #%s",
                series_name,
                issue_number,
            )
            return existing_variants

        cv_issue = matching_issues[0]

        if not full_anchor.get("desc") and cv_issue.get("description"):
            full_anchor["desc"] = _strip_html(cv_issue["description"])

        if not full_anchor.get("cover_date") and cv_issue.get("cover_date"):
            full_anchor["cover_date"] = cv_issue["cover_date"]

        cv_images = []

        main_image = cv_issue.get("image") or {}
        main_url = main_image.get("original_url") or main_image.get("super_url")
        if main_url:
            cv_images.append({
                "url": main_url,
                "caption": "Cover A (Comic Vine)",
                "letter": "A",
            })

        for index, associated_image in enumerate(
            cv_issue.get("associated_images") or [],
            start=1,
        ):
            image_url = associated_image.get("original_url") or associated_image.get(
                "super_url"
            )
            if not image_url:
                continue

            caption = (
                str(associated_image.get("caption") or "").strip()
                or f"Variant Cover {index} (Comic Vine)"
            )
            cv_images.append({
                "url": image_url,
                "caption": caption,
                "letter": _extract_cover_letter(caption),
            })

        if not cv_images:
            return existing_variants

        merged = [dict(variant) for variant in existing_variants]
        used_urls = {
            str(variant.get("image") or "")
            for variant in merged
            if variant.get("image")
        }

        # Only match an existing variant when both sources explicitly identify
        # the same cover letter. Never use list position as a proxy for identity.
        cv_by_letter = {}
        for index, image in enumerate(cv_images):
            letter = image["letter"]
            if letter and letter not in cv_by_letter:
                cv_by_letter[letter] = (index, image)

        matched_indices = set()
        patched_count = 0

        for variant in merged:
            variant_letter = _extract_cover_letter(variant.get("name") or "")
            match = cv_by_letter.get(variant_letter) if variant_letter else None

            if not match:
                continue

            cv_index, cv_image = match
            if cv_index in matched_indices:
                continue

            changed = False
            existing_image = str(variant.get("image") or "")

            if not existing_image and cv_image["url"] not in used_urls:
                variant["image"] = cv_image["url"]
                variant["source"] = variant.get("source") or "comicvine"
                used_urls.add(cv_image["url"])
                changed = True

            if not variant.get("name") and cv_image["caption"]:
                variant["name"] = cv_image["caption"]
                changed = True

            if changed:
                matched_indices.add(cv_index)
                patched_count += 1

        # Keep unmatched Comic Vine images as separately identified records.
        # Do not invent UPCs or claim an unverified barcode.
        added_count = 0
        for index, cv_image in enumerate(cv_images):
            if index in matched_indices or cv_image["url"] in used_urls:
                continue

            merged.append({
                "id": f"cv_{cv_issue.get('id')}_{index + 1}",
                "name": cv_image["caption"],
                "upc": "",
                "image": cv_image["url"],
                "source": "comicvine",
            })
            used_urls.add(cv_image["url"])
            added_count += 1

        if patched_count or added_count:
            logger.info(
                "Spectacle: Comic Vine enriched %s #%s "
                "(patched %d existing, added %d covers)",
                series_name,
                issue_number,
                patched_count,
                added_count,
            )

        return merged

    except Exception as exc:
        logger.warning(
            "Spectacle: Comic Vine enrichment failed (non-fatal): %s",
            exc,
        )
        return existing_variants
