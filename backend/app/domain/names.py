"""Normalização de nomes: minúsculas, sem acentos, sem pontuação, espaços únicos."""
import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")


def normalize(text: str | None) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().replace("_", " ")
    t = _PUNCT.sub(" ", t)
    return _SPACES.sub(" ", t).strip()


def player_search_text(variants: list[str | None]) -> str:
    """Todas as variantes normalizadas de um jogador, separadas por ' | '."""
    out: list[str] = []
    for v in variants:
        n = normalize(v)
        if n and n not in out:
            out.append(n)
    return " | ".join(out)
