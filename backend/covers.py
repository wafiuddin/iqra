"""Explicit, bounded book-catalog lookups. Source PDFs stay on the machine."""
from __future__ import annotations

import io
import json
import re
import threading
import time
import warnings
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_HOSTS = {"openlibrary.org", "covers.openlibrary.org"}
USER_AGENT = "Iqra/1.0 (local personal ebook studio)"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
_search_lock = threading.Lock()
_download_slots = threading.BoundedSemaphore(4)
_last_search = 0.0


class CoverError(ValueError):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def request_bytes(url, params=None, limit=MAX_IMAGE_BYTES):
    """Only fixed provider HTTPS endpoints; never accept arbitrary client URLs."""
    global _last_search
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or parsed.port not in (None, 443) or parsed.username or parsed.password:
        raise CoverError("Unsupported cover provider address.", 400)
    if parsed.hostname == "openlibrary.org":
        # Personal, human-triggered lookup: observe the provider's 1 request/sec limit.
        with _search_lock:
            delay = 1.05 - (time.monotonic() - _last_search)
            if delay > 0:
                time.sleep(delay)
            _last_search = time.monotonic()
    try:
        with _download_slots, httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=False,
                                         headers={"User-Agent": USER_AGENT, "Accept": "application/json,image/*"}) as client:
            # The official cover API redirects to Internet Archive's image archives.
            # Follow only HTTPS redirects within those provider-owned domains.
            current_url = url
            for hop in range(5):
                with client.stream("GET", current_url, params=params if hop == 0 else None) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        next_url = urljoin(str(response.url), response.headers.get("location", ""))
                        destination = urlparse(next_url)
                        host = destination.hostname or ""
                        archive_host = host == "archive.org" or host.endswith(".archive.org")
                        allowed_cover_redirect = parsed.hostname == "covers.openlibrary.org" and (host == "covers.openlibrary.org" or archive_host)
                        if (destination.scheme != "https" or destination.username or destination.password
                                or destination.port not in (None, 443) or not allowed_cover_redirect):
                            raise CoverError("The cover provider redirected to an unsupported address.")
                        current_url = next_url
                        continue
                    if response.status_code == 404:
                        raise CoverError("This cover is no longer available. Choose another suggestion.", 404)
                    if response.status_code in (403, 429):
                        raise CoverError("Open Library is limiting requests right now. Please try again in a moment.", 503)
                    if response.status_code != 200:
                        raise CoverError("Open Library could not complete this request. Please try again later.")
                    content_length = response.headers.get("content-length", "")
                    if content_length.isdigit() and int(content_length) > limit:
                        raise CoverError("The cover provider returned a file that is too large.")
                    content = bytearray()
                    for chunk in response.iter_bytes(65536):
                        content.extend(chunk)
                        if len(content) > limit:
                            raise CoverError("The cover provider returned a file that is too large.")
                    return bytes(content), response.headers.get("content-type", "").split(";")[0].lower()
            raise CoverError("The cover provider returned too many redirects. Choose another suggestion.")
    except httpx.TimeoutException as exc:
        raise CoverError("The cover search timed out. Check your internet connection and try again.", 504) from exc
    except httpx.HTTPError as exc:
        raise CoverError("Could not reach Open Library. Check your internet connection and try again.", 503) from exc


def search_covers(title, author=""):
    params = {"title": title.strip(), "fields": "key,title,author_name,cover_i,first_publish_year", "limit": 20}
    if author.strip():
        params["author"] = author.strip()
    raw, content_type = request_bytes("https://openlibrary.org/search.json", params=params, limit=2 * 1024 * 1024)
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise CoverError("Open Library returned an unreadable search response. Try again later.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("docs"), list):
        raise CoverError("Open Library returned an unexpected search response. Try again later.")
    candidates = []
    seen = set()
    for entry in data["docs"]:
        if not isinstance(entry, dict):
            continue
        cover_id = entry.get("cover_i")
        key = entry.get("key", "")
        if not isinstance(key, str):
            continue
        match = re.fullmatch(r"(?:/works/)?(OL\d+W)", key)
        title_value = entry.get("title")
        if type(cover_id) is not int or not 0 < cover_id < 10**12 or cover_id in seen or not match or not isinstance(title_value, str) or not title_value.strip():
            continue
        authors = entry.get("author_name")
        author_value = ", ".join(name for name in authors[:5] if isinstance(name, str)) if isinstance(authors, list) else ""
        year = entry.get("first_publish_year")
        candidates.append({"cover_id": cover_id, "title": title_value[:500], "author": author_value[:500],
                           "year": year if type(year) is int and 0 < year < 3000 else None,
                           "source_url": "https://openlibrary.org/works/" + match.group(1)})
        seen.add(cover_id)
        if len(candidates) == 8:
            break
    return candidates


def search_cover_suggestions(title, author=""):
    """Retry a broader Open Library query only when the first has no matches."""
    candidates = search_covers(title, author)
    main_title = re.split(r"[:：]", title, maxsplit=1)[0].strip()
    message = ""
    if not candidates and main_title and (author.strip() or main_title != title.strip()):
        candidates = search_covers(main_title, "")
        message = "Also checked the main title without the author."
    response = {"provider": "Open Library", "candidates": [
        dict(item, candidate_id=f"openlibrary:{item['cover_id']}", source="openlibrary", provider="Open Library")
        for item in candidates
    ]}
    if message:
        response["message"] = message
    return response


def fetch_candidate(candidate, size="L"):
    if candidate.get("source", "openlibrary") != "openlibrary":
        raise CoverError("This cover suggestion is no longer available. Search Open Library again.", 400)
    return fetch_cover(candidate.get("cover_id"), size)


def fetch_cover(cover_id, size="L"):
    if type(cover_id) is not int or not 0 < cover_id < 10**12 or size not in {"M", "L"}:
        raise CoverError("Invalid cover selection.", 400)
    raw, media_type = request_bytes(f"https://covers.openlibrary.org/b/id/{cover_id}-{size}.jpg", params={"default": "false"})
    return normalize_cover(raw, media_type)


def normalize_cover(raw, media_type=None):
    """Validate and flatten local or catalog artwork into an export-ready JPEG."""
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise CoverError("Choose a cover image smaller than 8 MB.", 400)
    if media_type and media_type not in {"image/jpeg", "image/png", "image/webp", "application/octet-stream"}:
        raise CoverError("Choose a JPG, PNG, or WebP cover image.", 400)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as original:
                if original.format not in {"JPEG", "PNG", "WEBP"}:
                    raise CoverError("Choose a JPG, PNG, or WebP cover image.", 400)
                if original.width * original.height > 24_000_000:
                    raise CoverError("This cover has too many pixels to process safely. Choose another suggestion.")
                if min(original.size) < 40:
                    raise CoverError("This cover image is missing or too small. Choose another suggestion.", 404)
                original.load()
                cover = ImageOps.exif_transpose(original)
                if cover.mode in ("RGBA", "LA") or (cover.mode == "P" and "transparency" in cover.info):
                    rgba = cover.convert("RGBA")
                    rgb = Image.new("RGB", rgba.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                    cover = rgb
                else:
                    cover = cover.convert("RGB")
                cover.thumbnail((1800, 2400), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                cover.save(output, "JPEG", quality=93, optimize=True)
                return output.getvalue()
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        if isinstance(exc, CoverError):
            raise
        raise CoverError("This cover image could not be read. Choose another suggestion.") from exc
