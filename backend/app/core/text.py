import hashlib
import re
import unicodedata

_ws = re.compile(r"\s+")


def normalise_text(text: str) -> str:
    """Canonical form used for duplicate detection: NFKC, case-folded, collapsed whitespace."""
    return _ws.sub(" ", unicodedata.normalize("NFKC", text)).strip().casefold()


def embedding_text(text: str) -> str:
    """What the embedding model sees: normalise_text plus punctuation removed, except inside a word or number
    ("don't", "3.14", "e-mail" stay). Small sentence models weigh a trailing full stop or a comma heavily:
    "Ağıl yaşda deyil başdadır" and the same with ", ... ." scored 0.855 cosine, below unrelated short answers.
    Cleaned, punctuation-only variants embed identically."""
    text = normalise_text(text)
    out = []
    for i, ch in enumerate(text):
        if unicodedata.category(ch).startswith("P"):
            inside = 0 < i < len(text) - 1 and text[i - 1].isalnum() and text[i + 1].isalnum()
            out.append(ch if inside else " ")
        else:
            out.append(ch)
    return _ws.sub(" ", "".join(out)).strip() or text


def text_hash(text: str) -> str:
    return hashlib.sha256(normalise_text(text).encode("utf-8")).hexdigest()


def content_hash(model_name: str, text: str) -> str:
    """Hash of exactly what was embedded with which model. Unchanged hash means the stored vector is still valid."""
    return hashlib.sha256(f"{model_name}\x00{text}".encode()).hexdigest()
