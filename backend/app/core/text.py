import hashlib
import re
import unicodedata

_ws = re.compile(r"\s+")


def normalise_text(text: str) -> str:
    """Canonical form used for duplicate detection: NFKC, case-folded, collapsed whitespace."""
    return _ws.sub(" ", unicodedata.normalize("NFKC", text)).strip().casefold()


def text_hash(text: str) -> str:
    return hashlib.sha256(normalise_text(text).encode("utf-8")).hexdigest()


def content_hash(model_name: str, text: str) -> str:
    """Hash of exactly what was embedded with which model. Unchanged hash means the stored vector is still valid."""
    return hashlib.sha256(f"{model_name}\x00{text}".encode()).hexdigest()
