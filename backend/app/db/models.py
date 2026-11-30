"""Modelo de dados. Todos os horários em UTC (timestamptz)."""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, DateTime, Enum, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _enum(cls):
    return Enum(cls, name=cls.__name__.lower(), values_callable=lambda e: [m.value for m in e])


class Role(str, enum.Enum):
    user = "user"
    admin = "admin"


class RoundStatus(str, enum.Enum):
    scheduled = "scheduled"      # calendário conhecido, sem rascunho
    in_review = "in_review"      # rascunho gerado, aguardando o admin
    published = "published"      # perguntas no ar
    locked = "locked"            # todas as perguntas travadas, jogos em andamento
    closing = "closing"          # jogos encerrados, aguardando estabilização / conferência
    closed = "closed"            # corrigida e pontuada; aguardando "Confirmar e enviar"
    results_sent = "results_sent"


class MatchStatus(str, enum.Enum):
    scheduled = "scheduled"
    live = "live"
    finished = "finished"
    postponed = "postponed"
    cancelled = "cancelled"
    interrupted = "interrupted"
    abandoned = "abandoned"
    awarded = "awarded"


class QuestionStatus(str, enum.Enum):
    draft = "draft"
    approved = "approved"
    rejected = "rejected"
    published = "published"
    graded = "graded"
    deferred = "deferred"  # depende de jogo adiado
    void = "void"          # anulada: ninguém pontua


class TokenKind(str, enum.Enum):
    verify_email = "verify_email"
    reset_password = "reset_password"
    unsubscribe = "unsubscribe"


class EventKind(str, enum.Enum):
    goal = "goal"
    penalty_goal = "penalty_goal"
    own_goal = "own_goal"
    penalty_missed = "penalty_missed"
    yellow_card = "yellow_card"
    second_yellow = "second_yellow"  # expulsão por segundo amarelo
    red_card = "red_card"            # vermelho direto
    var = "var"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---------------------------------------------------------------- usuários


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(30))
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role), default=Role.user)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    privacy_version: Mapped[str] = mapped_column(String(20))
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=True)  # e-mails não essenciais
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_version: Mapped[int] = mapped_column(Integer, default=0)  # invalida sessões
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_users_email_lower", func.lower(email), unique=True),
        Index("uq_users_display_name_lower", func.lower(display_name), unique=True),
    )


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[TokenKind] = mapped_column(_enum(TokenKind))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------- campeonato


class Season(Base):
    __tablename__ = "seasons"
    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(80))
    flashscore_link: Mapped[str] = mapped_column(String(200))
    flashscore_tournament_id: Mapped[str | None] = mapped_column(String(20))
    flashscore_stage_id: Mapped[str | None] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    flashscore_id: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))  # nome exibido em pt-BR
    flashscore_name: Mapped[str] = mapped_column(String(80))
    short_name: Mapped[str | None] = mapped_column(String(10))
    slug: Mapped[str] = mapped_column(String(80))
    flashscore_link: Mapped[str | None] = mapped_column(String(200))
    logo_url: Mapped[str | None] = mapped_column(String(300))


class Round(TimestampMixin, Base):
    __tablename__ = "rounds"
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("seasons.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[RoundStatus] = mapped_column(_enum(RoundStatus), default=RoundStatus.scheduled)
    first_kickoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_kickoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    draft_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    results_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    results_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False)

    season: Mapped[Season] = relationship()
    __table_args__ = (UniqueConstraint("season_id", "number"),)


class Match(TimestampMixin, Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    flashscore_id: Mapped[str] = mapped_column(String(20), unique=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("seasons.id"), index=True)
    # rodada oficial (Flashscore) e rodada onde o jogo conta (regra de adiados)
    original_round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"), index=True)
    effective_round_id: Mapped[int | None] = mapped_column(ForeignKey("rounds.id"), index=True)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    kickoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[MatchStatus] = mapped_column(_enum(MatchStatus), default=MatchStatus.scheduled)
    home_score: Mapped[int | None] = mapped_column(Integer)
    away_score: Mapped[int | None] = mapped_column(Integer)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    events_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    events_hash: Mapped[str | None] = mapped_column(String(64))
    stable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # dados conferidos 2h após o fim
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # resultado corrigido pelo admin
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    home_team: Mapped[Team] = relationship(foreign_keys=[home_team_id], lazy="joined")
    away_team: Mapped[Team] = relationship(foreign_keys=[away_team_id], lazy="joined")
    events: Mapped[list[MatchEvent]] = relationship(
        back_populates="match", cascade="all, delete-orphan", order_by="MatchEvent.seq"
    )

    @property
    def label(self) -> str:
        return f"{self.home_team.name} x {self.away_team.name}"


class RoundMatch(Base):
    """Lista congelada de jogos que compõem uma rodada no quiz (gravada no rascunho)."""
    __tablename__ = "round_match_set"
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id", ondelete="CASCADE"), primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # preenchido no fechamento quando o jogo não foi disputado dentro da rodada:
    # o jogo deixa de contar nos fatos desta rodada (pode passar a contar em outra)
    excluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    excluded_reason: Mapped[str | None] = mapped_column(String(200))


class Player(TimestampMixin, Base):
    __tablename__ = "players"
    id: Mapped[int] = mapped_column(primary_key=True)
    flashscore_id: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))           # nome no elenco (ex.: "de Arrascaeta Giorgian")
    full_name: Mapped[str | None] = mapped_column(String(160))  # /players/details (ex.: "Giorgian de Arrascaeta")
    short_name: Mapped[str | None] = mapped_column(String(80))  # nome conhecido (slug: "Hulk", "Pedro")
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"), index=True)
    position: Mapped[str | None] = mapped_column(String(30))
    shirt_number: Mapped[int | None] = mapped_column(Integer)
    photo_url: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    search_text: Mapped[str] = mapped_column(Text, default="")  # variantes normalizadas (índice trigram)

    team: Mapped[Team | None] = relationship(lazy="joined")
    aliases: Mapped[list[PlayerAlias]] = relationship(back_populates="player", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_players_search_trgm", "search_text", postgresql_using="gin",
              postgresql_ops={"search_text": "gin_trgm_ops"}),
    )


class PlayerAlias(Base):
    __tablename__ = "player_aliases"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(120))
    alias_norm: Mapped[str] = mapped_column(String(120))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    player: Mapped[Player] = relationship(back_populates="aliases")
    __table_args__ = (
        UniqueConstraint("player_id", "alias_norm"),
        Index("ix_alias_norm_trgm", "alias_norm", postgresql_using="gin",
              postgresql_ops={"alias_norm": "gin_trgm_ops"}),
    )


class MatchEvent(Base):
    __tablename__ = "match_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[EventKind] = mapped_column(_enum(EventKind))
    minute: Mapped[str | None] = mapped_column(String(10))
    side: Mapped[str | None] = mapped_column(String(4))  # home | away (lado do jogador / do gol)
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    player_flashscore_id: Mapped[str | None] = mapped_column(String(20))
    player_name: Mapped[str | None] = mapped_column(String(120))
    assist_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    assist_flashscore_id: Mapped[str | None] = mapped_column(String(20))
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)

    match: Mapped[Match] = relationship(back_populates="events")


# ---------------------------------------------------------------- perguntas


class QuestionTemplate(Base):
    __tablename__ = "question_templates"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    answer_type: Mapped[str] = mapped_column(String(20))
    default_points: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)


class Question(TimestampMixin, Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id", ondelete="CASCADE"), index=True)
    credited_round_id: Mapped[int | None] = mapped_column(ForeignKey("rounds.id"), index=True)
    template_key: Mapped[str] = mapped_column(ForeignKey("question_templates.key"))
    position: Mapped[int | None] = mapped_column(Integer)
    statement: Mapped[str] = mapped_column(Text)
    answer_type: Mapped[str] = mapped_column(String(20))
    options: Mapped[list | None] = mapped_column(JSONB)
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    rule_text: Mapped[str] = mapped_column(Text, default="")
    points: Mapped[int] = mapped_column(Integer)
    lock_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[QuestionStatus] = mapped_column(_enum(QuestionStatus), default=QuestionStatus.draft)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    correct_answer: Mapped[dict | None] = mapped_column(JSONB)
    correct_display: Mapped[str | None] = mapped_column(Text)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_override: Mapped[bool] = mapped_column(Boolean, default=False)
    void_reason: Mapped[str | None] = mapped_column(Text)

    round: Mapped[Round] = relationship(foreign_keys=[round_id])
    matches: Mapped[list[Match]] = relationship(secondary="question_matches", lazy="selectin")


class QuestionMatch(Base):
    __tablename__ = "question_matches"
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)


class Answer(TimestampMixin, Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    value: Mapped[dict] = mapped_column(JSONB)
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    points_awarded: Mapped[int] = mapped_column(Integer, default=0)

    question: Mapped[Question] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("user_id", "question_id"),)


class RoundScore(Base):
    __tablename__ = "round_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id", ondelete="CASCADE"), index=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    exact_score_hits: Mapped[int] = mapped_column(Integer, default=0)
    rank: Mapped[int | None] = mapped_column(Integer)
    # posição no ranking geral depois desta rodada e variação
    season_rank: Mapped[int | None] = mapped_column(Integer)
    season_rank_delta: Mapped[int | None] = mapped_column(Integer)
    season_points: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("user_id", "round_id"),)


class SeasonScore(Base):
    __tablename__ = "season_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("seasons.id", ondelete="CASCADE"), index=True)
    total_points: Mapped[int] = mapped_column(Integer, default=0)
    total_correct: Mapped[int] = mapped_column(Integer, default=0)
    total_exact: Mapped[int] = mapped_column(Integer, default=0)
    rank: Mapped[int | None] = mapped_column(Integer)
    prev_rank: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("user_id", "season_id"),)


# ---------------------------------------------------------------- operação


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class EmailLog(Base):
    __tablename__ = "email_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    to_address: Mapped[str] = mapped_column(String(254))
    template: Mapped[str] = mapped_column(String(60))
    subject: Mapped[str] = mapped_column(String(200))
    dedupe_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    context: Mapped[dict] = mapped_column(JSONB, default=dict)  # dados para renderizar no envio
    essential: Mapped[bool] = mapped_column(Boolean, default=True)  # não essenciais respeitam descadastro
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | sent | failed | skipped
    provider_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiCache(Base):
    __tablename__ = "api_cache"
    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(60), index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


__all__ = [n for n in dir() if not n.startswith("_")]
