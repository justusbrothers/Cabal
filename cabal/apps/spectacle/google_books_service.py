# /plugins/Cabal/cabal/apps/spectacle/google_books_service.py

import logging
import os

import requests

logger = logging.getLogger("Spectacle")


def fetch_issue_via_google_books(barcode: str):
    """
    Queries Google Books API using a 13-digit ISBN (Bookland EAN) with an API key.
    Returns (full_anchor, all_issue_variants, issue_id) formatted to match Spectacle schema.
    """
    clean_isbn = "".join(c for c in str(barcode) if c.isdigit())

    if not clean_isbn.startswith(("978", "979")):
        return None, [], None

    url = "https://www.googleapis.com/books/v1/volumes"
    params = {"q": f"isbn:{clean_isbn}"}

    api_key = os.getenv("GOOGLE_BOOKS_API_KEY")
    if api_key:
        params["key"] = api_key
    else:
        logger.warning(
            "Spectacle: GoogleBooksService: GOOGLE_BOOKS_API_KEY environment variable is not set."
        )

    logger.debug("Spectacle: GoogleBooksService: Querying API for ISBN: %s", clean_isbn)

    try:
        response = requests.get(url, params=params, timeout=5)
        if response.status_code != 200:
            logger.warning(
                "Spectacle: GoogleBooksService request failed HTTP status %s: %s",
                response.status_code,
                response.text,
            )

            return None, [], None

        data = response.json()
        if data.get("totalItems", 0) == 0 or not data.get("items"):
            logger.warning(
                "Spectacle: GoogleBooksService found no items for ISBN %s", clean_isbn
            )

            return None, [], None

        item = data["items"][0]
        logger.info(
            "Spectacle.google_books_service.fetch_issue_via_google_books -> item: %s",
            item,
        )

        volume_info = item.get("volumeInfo", {})
        book_id = item.get("id", clean_isbn)

        # Handle high-res cover image selection safely
        image_links = volume_info.get("imageLinks", {})
        logger.info(
            "Spectacle.google_books_service.fetch_issue_via_google_books -> image_links: %s",
            image_links,
        )
        cover_image = (
            image_links.get("extraLarge")
            or image_links.get("large")
            or image_links.get("medium")
            or image_links.get("smallThumbnail")
            or image_links.get("small")
            or image_links.get("thumbnail", "")
        )
        if cover_image:
            cover_image = cover_image.replace("http://", "https://")

        logger.info(
            "Spectacle.google_books_service.fetch_issue_via_google_books -> cover_image: %s",
            cover_image,
        )

        pub_date = volume_info.get("publishedDate", "")
        title = volume_info.get("title", "Unknown Title")
        subtitle = volume_info.get("subtitle", "")
        full_title = f"{title}: {subtitle}" if subtitle else title

        full_anchor = {
            "id": f"gb_{book_id}",
            "series": {
                "id": None,
                "name": full_title,
                "volume": 1,
                "publisher": {
                    "name": volume_info.get("publisher", "Unknown Publisher")
                },
            },
            "number": "TPB",
            "price": None,
            "store_date": pub_date,
            "variant": "Trade Paperback",
            "image": cover_image,
            "desc": volume_info.get("description", ""),
        }

        all_issue_variants = []

        logger.info(
            "Spectacle: GoogleBooksService successfully retrieved trade: %s", full_title
        )

        return full_anchor, all_issue_variants, f"gb_{book_id}"

    except Exception as err:
        logger.exception("Spectacle: GoogleBooksService query exception: %s", err)

        return None, [], None
