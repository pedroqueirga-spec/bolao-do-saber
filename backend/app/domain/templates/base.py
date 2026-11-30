"""Infraestrutura dos modelos de pergunta.

Para criar um modelo novo:
1. Subclasse de `Template` em `app/domain/templates/` com `key`, `name`,
   `answer_type`, `scope`, `category` e as funções `variants()` (gera
   rascunhos) e `solve()` (correção). Decore com `@register`.
2. Escreva os testes de correção em tests/unit/test_templates.py.
3. O seed (`manage seed`) cria a linha em question_templates (pontos/ativo).
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

from app.core.errors import AppError
from app.domain.facts import RoundFacts

YES_NO = [{"value": "sim", "label": "Sim"}, {"value": "nao", "label": "Não"}]


# ------------------------------------------------------------------ contexto


@dataclass(frozen=True)
class MatchInfo:
    id: int
    home_team_id: int
    away_team_id: int
    home_name: str
    away_name: str
    kickoff_at: datetime | None
    is_classic: bool = False

    @property
    def label(self) -> str:
        return f"{self.home_name} x {self.away_name}"


@dataclass(frozen=True)
class ScorerInfo:
    player_id: int
    name: str
    team_id: int
    team_name: str
    goals: int


@dataclass
class GenerationContext:
    round_number: int
    matches: list[MatchInfo]
    standings: list[int]                     # team_ids do 1º ao último antes da rodada
    top_scorers: list[ScorerInfo]            # artilharia antes da rodada
    team_names: dict[int, str]
    recent_statements: list[set[str]]        # enunciados das rodadas anteriores (mais recente primeiro)
    config: dict[str, Any] = field(default_factory=dict)
    points: dict[str, int] = field(default_factory=dict)  # pontos por modelo (tabela question_templates)

    def team_match(self, team_id: int) -> MatchInfo | None:
        return next((m for m in self.matches if team_id in (m.home_team_id, m.away_team_id)), None)


@dataclass
class Draft:
    template_key: str
    statement: str
    answer_type: str
    options: list[dict] | None
    params: dict
    points: int
    rule_text: str
    match_ids: list[int]
    scope: str
    category: str
    variant: str = ""


@dataclass(frozen=True)
class Solution:
    status: str                       # "ok" | "deferred" | "void"
    correct: dict | None = None       # resposta correta (JSON)
    display: str = ""                 # texto do gabarito
    accept: Callable[[dict], bool] | None = None
    reason: str = ""

    def is_correct(self, value: dict) -> bool:
        return bool(self.accept and self.accept(value))


# ------------------------------------------------------------------ modelos


class Template:
    key: ClassVar[str]
    name: ClassVar[str]
    answer_type: ClassVar[str]      # yes_no | choice | number | score | player
    scope: ClassVar[str] = "round"  # round: rodada inteira | match: jogo(s) específico(s)
    category: ClassVar[str] = "gols"  # gols | cartoes | resultado
    default_points: ClassVar[int] = 10

    def variants(self, ctx: GenerationContext, rng: random.Random) -> list[Draft]:
        raise NotImplementedError

    def solve(self, q: QuestionLike, facts: RoundFacts, config: dict) -> Solution:
        raise NotImplementedError

    # -------------------------------------------------- utilidades comuns

    def draft(self, ctx: GenerationContext, statement: str, *, options=None, params=None,
              rule: str, match_ids=None, variant: str = "", points: int | None = None,
              category: str | None = None) -> Draft:
        return Draft(template_key=self.key, statement=statement, answer_type=self.answer_type,
                     options=options, params=params or {}, rule_text=rule,
                     points=points or ctx.points.get(self.key, self.default_points),
                     match_ids=list(match_ids or []), scope=self.scope, category=category or self.category,
                     variant=variant)

    def validate_answer(self, q: QuestionLike, value: dict) -> dict:
        """Normaliza e valida a resposta do participante (mensagens em pt-BR)."""
        t = q.answer_type
        if not isinstance(value, dict):
            raise AppError("Resposta inválida.")
        if t in ("yes_no", "choice"):
            choice = str(value.get("choice", ""))
            if choice not in {o["value"] for o in (q.options or [])}:
                raise AppError("Escolha uma das opções.")
            return {"choice": choice}
        if t == "number":
            try:
                n = int(value.get("number"))
            except (TypeError, ValueError):
                raise AppError("Informe um número inteiro.") from None
            lo, hi = q.params.get("min", 0), q.params.get("max", 99)
            if not lo <= n <= hi:
                raise AppError(f"Informe um número entre {lo} e {hi}.")
            return {"number": n}
        if t == "score":
            try:
                h, a = int(value.get("home")), int(value.get("away"))
            except (TypeError, ValueError):
                raise AppError("Informe os dois placares.") from None
            if not (0 <= h <= 20 and 0 <= a <= 20):
                raise AppError("Placar inválido.")
            return {"home": h, "away": a}
        if t == "player":
            try:
                pid = int(value.get("player_id"))
            except (TypeError, ValueError):
                raise AppError("Escolha um jogador da lista.") from None
            return {"player_id": pid}
        raise AppError("Tipo de resposta desconhecido.")

    def format_answer(self, q: QuestionLike, value: dict | None, player_names: dict[int, str]) -> str:
        if not value:
            return "—"
        if "choice" in value:
            return next((o["label"] for o in (q.options or []) if o["value"] == value["choice"]), value["choice"])
        if "number" in value:
            return str(value["number"])
        if "home" in value:
            return f"{value['home']} x {value['away']}"
        if "player_id" in value:
            return player_names.get(value["player_id"], f"Jogador #{value['player_id']}")
        if "choices" in value:
            labels = [self.format_answer(q, {"choice": c}, player_names) for c in value["choices"]]
            return " ou ".join(labels)
        if "player_ids" in value:
            return " ou ".join(player_names.get(p, f"#{p}") for p in value["player_ids"])
        return str(value)


class QuestionLike:
    """Protocolo mínimo (o modelo ORM Question e os testes satisfazem)."""
    answer_type: str
    options: list[dict] | None
    params: dict
    statement: str


@dataclass
class Q:
    """Pergunta simples para testes e pré-visualização."""
    answer_type: str
    options: list[dict] | None
    params: dict
    statement: str = ""
    template_key: str = ""


REGISTRY: dict[str, Template] = {}


def register(cls: type[Template]) -> type[Template]:
    REGISTRY[cls.key] = cls()
    return cls


def get_template(key: str) -> Template:
    try:
        return REGISTRY[key]
    except KeyError:
        raise AppError(f"Modelo de pergunta desconhecido: {key}") from None


def as_q(d: Draft) -> Q:
    return Q(answer_type=d.answer_type, options=d.options, params=d.params, statement=d.statement,
             template_key=d.template_key)
