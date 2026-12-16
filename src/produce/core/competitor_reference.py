"""Safe, local parsing of user-supplied YouTube channel references."""

import re
import unicodedata
from urllib.parse import unquote, urlsplit

CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}\Z")


def _is_handle(value: str) -> bool:
    if not value.startswith("@") or not 1 <= len(value[1:]) <= 30:
        return False
    return all(unicodedata.category(ch)[0] in {"L", "N", "M"} or ch in "_.-·" for ch in value[1:])


def parse_reference(value: object) -> tuple[str, str | None]:
    """Return a safe canonical reference and channel ID, if directly provided.

    A handle is only an unverified lookup key. A validated URL is never fetched.
    Query parameters and fragments on ordinary share links are discarded.
    """
    if not isinstance(value, str) or not value or len(value) > 500 or value != value.strip():
        raise ValueError("invalid reference")
    if CHANNEL_ID.fullmatch(value):
        return value, value
    if _is_handle(value):
        return value, None
    try:
        parts = urlsplit(value)
        path = unquote(parts.path, encoding="utf-8", errors="strict").rstrip("/")
    except (ValueError, UnicodeError) as exc:
        raise ValueError("invalid reference") from exc
    if parts.scheme != "https" or parts.netloc.lower() not in {"youtube.com", "www.youtube.com"}:
        raise ValueError("invalid reference")
    prefix = "/channel/"
    if path.startswith(prefix) and CHANNEL_ID.fullmatch(path.removeprefix(prefix)):
        cid = path.removeprefix(prefix)
        return "https://www.youtube.com/channel/" + cid, cid
    if path.startswith("/") and _is_handle(path[1:]):
        return "https://www.youtube.com/" + path[1:], None
    raise ValueError("invalid reference")
