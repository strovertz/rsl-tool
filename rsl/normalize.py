"""Normalização de DOI, título, autores e ano (especificação §7)."""
from __future__ import annotations

import re
import unicodedata

_DOI_PREFIX = re.compile(r"^(?:https?://)?(?:dx\.)?(?:www\.)?doi\.org/", re.I)
_TAG = re.compile(r"<[^>]+>")
_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_YEAR = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)")
_ROMAN = re.compile(r"^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    d = str(doi).strip().lower()
    d = re.sub(r"\s+", "", d)
    for _ in range(2):
        d = _DOI_PREFIX.sub("", d)
        if d.startswith("doi:"):
            d = d[4:]
    d = d.strip().rstrip(".")
    return d or None


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    t = _TAG.sub(" ", str(title))
    t = strip_accents(t).lower()
    t = _NON_ALNUM.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


_ROMAN_STOP = frozenset({"mix", "civil", "dim", "mid", "vivid", "lid", "mild", "cd", "dc", "cv", "ci", "dl",
                         "lc", "mi", "di", "li", "md", "mm", "cc", "cli", "xml"})
_NUM_CONTEXT = frozenset({"part", "parte", "vol", "volume", "phase", "stage", "chapter", "edition",
                          "release", "version", "no", "number"})


def number_tokens(normalized_title: str) -> frozenset[str]:
    """Tokens numéricos ou romanos ("part ii", "2", "iii") de um título normalizado.

    Usado como salvaguarda: títulos quase iguais com numerais diferentes (Part I vs Part II)
    nunca são mesclados automaticamente.
    """
    out = set()
    toks = normalized_title.split()
    for i, tok in enumerate(toks):
        if tok.isdigit():
            out.add(str(int(tok)))
        elif len(tok) >= 2 and _ROMAN.match(tok) and tok not in _ROMAN_STOP:
            out.add(tok)
        elif tok in ("i", "v", "x") and i > 0 and toks[i - 1] in _NUM_CONTEXT:
            out.add(tok)
    return frozenset(out)


def split_authors(autores: str | None) -> list[str]:
    if not autores:
        return []
    s = str(autores).strip()
    if ";" in s:
        parts = s.split(";")
    elif re.search(r"\s+and\s+", s, re.I):
        parts = re.split(r"\s+and\s+", s, flags=re.I)
    else:
        parts = [s]
    return [p.strip() for p in parts if p.strip()]


def _is_initial(tok: str, others: int) -> bool:
    letters = re.sub(r"[^A-Za-zÀ-ɏ]", "", tok)
    if not letters:
        return True
    if len(letters) == 1:
        return True
    if "." in tok and len(letters) <= 3:
        return True  # "J.-P.", "Th."
    if others and tok.isupper() and len(letters) <= 2:
        return True  # "Smith JA"
    return False


def first_author_surname(autores: str | None) -> str | None:
    """Sobrenome normalizado (último token) do primeiro autor."""
    parts = split_authors(autores)
    if not parts:
        return None
    first = parts[0]
    if "," in first:
        first = first.split(",")[0]
    first = strip_accents(first)
    tokens = first.replace("-", " ").split()
    keep = [t for t in tokens if not _is_initial(t, len(tokens) - 1)]
    if not keep:
        keep = tokens
    if not keep:
        return None
    last = normalize_title(keep[-1])
    if not last:
        return None
    return last.split()[-1]


def parse_year(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value if 1800 <= value <= 2100 else None
    m = _YEAR.search(str(value))
    return int(m.group(1)) if m else None
