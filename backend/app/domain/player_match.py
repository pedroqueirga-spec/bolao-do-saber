"""Resolução do nome de jogador digitado pelo participante.

Regras (seção 6):
1. Normaliza (minúsculas, sem acentos, sem espaços extras).
2. Compara com nome do elenco, nome completo, nome curto/conhecido e apelidos.
3. Correspondência exata ÚNICA -> aceita (salva o ID do jogador).
4. Sem correspondência exata, ou mais de uma -> NÃO aceita; devolve até 5
   sugestões ("Você quis dizer…?") por similaridade (rapidfuzz).

Refinamento: se o texto é uma única palavra que bate exatamente com um jogador
mas também aparece no nome de outros (ex.: "Pedro", "Gabriel"), tratamos como
nome incompleto e pedimos confirmação, com o exato em primeiro lugar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz

from app.domain.names import normalize

MAX_SUGGESTIONS = 5
MIN_SCORE = 60


@dataclass(frozen=True)
class Candidate:
    id: int
    display: str
    variants: tuple[str, ...]  # já normalizadas
    team: str | None = None
    position: str | None = None
    photo_url: str | None = None
    active: bool = True

    @property
    def tokens(self) -> set[str]:
        return {t for v in self.variants for t in v.split()}


@dataclass
class MatchResult:
    status: str  # "ok" | "suggestions" | "not_found" | "too_short"
    player: Candidate | None = None
    suggestions: list[Candidate] = field(default_factory=list)


def _score(q: str, c: Candidate) -> float:
    best = 0.0
    for v in c.variants:
        s = max(
            fuzz.ratio(q, v),
            fuzz.token_set_ratio(q, v) - 3,      # ordem diferente / nome parcial
            fuzz.partial_ratio(q, v) - 8 if len(q) >= 4 else 0,  # prefixo/trecho
        )
        # bônus quando uma palavra do texto bate com uma palavra do nome (ex.: "veron")
        if any(fuzz.ratio(qt, vt) >= 85 for qt in q.split() for vt in v.split() if len(qt) >= 3):
            s += 5
        best = max(best, s)
    return best + (2 if c.active else 0)


def rank(q: str, candidates: list[Candidate], limit: int = MAX_SUGGESTIONS) -> list[Candidate]:
    scored = [(_score(q, c), c) for c in candidates]
    scored = [x for x in scored if x[0] >= MIN_SCORE]
    scored.sort(key=lambda x: (-x[0], x[1].display))
    return [c for _, c in scored[:limit]]


def resolve(text: str, candidates: list[Candidate]) -> MatchResult:
    q = normalize(text)
    if len(q) < 2:
        return MatchResult("too_short")
    exact = [c for c in candidates if q in c.variants]
    if len(exact) == 1:
        single_word = " " not in q
        others_share = single_word and any(q in c.tokens for c in candidates if c is not exact[0])
        if not others_share:
            return MatchResult("ok", player=exact[0])
    ranked = rank(q, candidates)
    # exatos primeiro (homônimos), depois os mais parecidos
    ordered = exact + [c for c in ranked if c not in exact]
    if not ordered:
        return MatchResult("not_found")
    return MatchResult("suggestions", suggestions=ordered[:MAX_SUGGESTIONS])


def autocomplete(text: str, candidates: list[Candidate], limit: int = 8) -> list[Candidate]:
    """A partir do 3º caractere: prefixo de palavra primeiro, depois similaridade."""
    q = normalize(text)
    if len(q) < 3:
        return []
    prefix = [c for c in candidates
              if any(v.startswith(q) or f" {q}" in f" {v}" for v in c.variants)]
    prefix.sort(key=lambda c: (not c.active, min(len(v) for v in c.variants), c.display))
    rest = [c for c in rank(q, candidates, limit) if c not in prefix]
    return (prefix + rest)[:limit]
