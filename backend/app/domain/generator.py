"""Seleção das perguntas do rascunho.

Regras:
- N perguntas (padrão 10) com enunciados diferentes entre si.
- Variedade: no máximo `max_gols` de gols, pelo menos `min_cartoes` de cartões e
  `min_resultado` de resultado; prioriza modelos diferentes.
- Nenhum enunciado da rodada anterior (regra dura); entre as variantes, prefere
  as usadas há mais tempo (histórico de K rodadas).
- Determinístico para a mesma semente (rodada), para reprodutibilidade.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from app.domain.templates import REGISTRY
from app.domain.templates.base import Draft, GenerationContext


@dataclass(frozen=True)
class MixRules:
    n: int = 10
    max_gols: int = 6
    min_cartoes: int = 1
    min_resultado: int = 2


def _recency(statement: str, ctx: GenerationContext) -> int:
    """0 = usado na rodada anterior ... K = nunca usado nas últimas K rodadas."""
    for i, used in enumerate(ctx.recent_statements):
        if statement in used:
            return i
    return len(ctx.recent_statements) + 1


def candidate_pool(ctx: GenerationContext, enabled: list[str], rng: random.Random,
                   exclude: set[str] = frozenset()) -> dict[str, list[Draft]]:
    banned = set(exclude) | (ctx.recent_statements[0] if ctx.recent_statements else set())
    pool: dict[str, list[Draft]] = {}
    for key in enabled:
        tpl = REGISTRY.get(key)
        if tpl is None:
            continue
        # mantém a ordem de prioridade do modelo (ex.: clássico primeiro); o histórico
        # de uso reordena (ordenação estável: variante usada há mais tempo primeiro)
        drafts = [d for d in tpl.variants(ctx, rng) if d.statement not in banned]
        drafts.sort(key=lambda d: -_recency(d.statement, ctx))
        if drafts:
            pool[key] = drafts
    return pool


def _count(chosen: list[Draft], cat: str) -> int:
    return sum(1 for d in chosen if d.category == cat)


def select(ctx: GenerationContext, enabled: list[str], seed: int, rules: MixRules = MixRules(),
           exclude: set[str] = frozenset()) -> list[Draft]:
    rng = random.Random(seed)
    pool = candidate_pool(ctx, enabled, rng, exclude)
    order = list(pool)
    rng.shuffle(order)
    chosen: list[Draft] = []
    used = set()

    def take(d: Draft) -> None:
        chosen.append(d)
        used.add(d.statement)

    # 1) mínimos de categoria
    for cat, minimum in (("cartoes", rules.min_cartoes), ("resultado", rules.min_resultado)):
        for key in order:
            if _count(chosen, cat) >= minimum:
                break
            if any(d.template_key == key for d in chosen):
                continue
            d = next((d for d in pool[key] if d.category == cat and d.statement not in used), None)
            if d:
                take(d)

    # 2) um por modelo, respeitando o teto de gols; 3) segundas variantes; 4) relaxa o teto
    for allow_repeat_template, enforce_cap in ((False, True), (True, True), (True, False)):
        for key in order:
            if len(chosen) >= rules.n:
                break
            if not allow_repeat_template and any(d.template_key == key for d in chosen):
                continue
            for d in pool[key]:
                if d.statement in used:
                    continue
                if enforce_cap and d.category == "gols" and _count(chosen, "gols") >= rules.max_gols:
                    continue
                take(d)
                break
        if len(chosen) >= rules.n:
            break

    keys = list(REGISTRY)
    chosen.sort(key=lambda d: (keys.index(d.template_key), d.statement))
    return chosen[: rules.n]


def replacement(ctx: GenerationContext, enabled: list[str], current: list[Draft], rejected: set[str],
                seed: int, rules: MixRules = MixRules()) -> Draft | None:
    """Nova pergunta para substituir uma rejeitada: modelo ainda não usado, se possível."""
    rng = random.Random(seed)
    taken = {d.statement for d in current} | set(rejected)
    pool = candidate_pool(ctx, enabled, rng, exclude=taken)
    used_keys = {d.template_key for d in current}
    gols = _count(current, "gols")
    ranked = []
    for key, drafts in pool.items():
        for d in drafts:
            ranked.append(((key in used_keys), d.category == "gols" and gols >= rules.max_gols,
                           -_recency(d.statement, ctx), rng.random(), d))
    ranked.sort(key=lambda x: x[:4])
    return ranked[0][-1] if ranked else None
