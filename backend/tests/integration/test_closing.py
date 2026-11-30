"""Fechamento, regra de adiados, pontuação, ranking e envio (seções 7, 8 e 9)."""
from datetime import timedelta

import pytest
from freezegun import freeze_time
from sqlalchemy import select

from app.core.errors import AppError
from app.db.models import (
    Answer, AuditLog, EmailLog, MatchStatus, QuestionStatus, RoundMatch, RoundScore, RoundStatus, SeasonScore,
)
from app.services import answers, closing, corrections, generation, scoring, sync
from tests.integration.builders import World
from tests.integration.conftest import make_player_user


@pytest.fixture
def w(db):
    return World(db, rounds=3, per_round=3)


def ans(db, user, q, value):
    with freeze_time(q.lock_at - timedelta(minutes=1)):
        return answers.submit(db, user, q.id, value)


def close_after(db, when):
    with freeze_time(when):
        return closing.run_closing(db)


# ------------------------------------------------------------------ prazos


class TestDeadlines:
    def test_server_side_lock_per_question(self, db, w):
        w.snapshot(1)
        general = w.question(1, "expulsoes", "3")
        exact = w.question(1, "placar_exato", match_id=w.m(1, 2).id)
        assert general.lock_at == w.m(1, 0).kickoff_at       # pergunta da rodada: 1º jogo
        assert exact.lock_at == w.m(1, 2).kickoff_at         # pergunta de jogo: aquele jogo
        u = make_player_user(db, "Ana")
        with freeze_time(w.m(1, 0).kickoff_at + timedelta(seconds=1)):
            with pytest.raises(AppError, match="Prazo encerrado") as e:
                answers.submit(db, u, general.id, {"choice": "sim"})
            assert e.value.status == 409
            answers.submit(db, u, exact.id, {"home": 1, "away": 0})  # este jogo ainda não começou
        with freeze_time(w.m(1, 2).kickoff_at):
            with pytest.raises(AppError, match="Prazo encerrado"):
                answers.submit(db, u, exact.id, {"home": 2, "away": 0})

    def test_can_edit_until_deadline(self, db, w):
        w.snapshot(1)
        q = w.question(1, "expulsoes", "3")
        u = make_player_user(db, "Ana")
        ans(db, u, q, {"choice": "sim"})
        ans(db, u, q, {"choice": "nao"})
        rows = db.scalars(select(Answer).where(Answer.user_id == u.id)).all()
        assert len(rows) == 1 and rows[0].value == {"choice": "nao"}

    def test_unverified_cannot_answer(self, db, w):
        w.snapshot(1)
        q = w.question(1, "expulsoes", "3")
        u = make_player_user(db, "Bia", verified=False)
        with pytest.raises(AppError, match="Confirme seu e-mail"):
            ans(db, u, q, {"choice": "sim"})

    def test_player_answer_saves_id(self, db, w):
        w.snapshot(1)
        q = w.question(1, "artilheiro_rodada", "0")
        u = make_player_user(db, "Ana")
        p = w.players[w.m(1, 0).home_team_id]
        a = ans(db, u, q, {"player_id": p.id, "text": "ignorado"})
        assert a.value == {"player_id": p.id}
        with pytest.raises(AppError, match="Jogador não encontrado"):
            ans(db, u, q, {"player_id": 999999})


# ------------------------------------------------------------------ fechamento normal


class TestClosing:
    def setup_round(self, db, w):
        w.snapshot(1)
        qs = {"exp": w.question(1, "expulsoes", "1"), "gols": w.question(1, "mandantes_vencem", "home"),
              "pe": w.question(1, "placar_exato", match_id=w.m(1, 0).id)}
        return qs

    def test_waits_for_stability_then_closes_and_scores(self, db, w, admin):
        qs = self.setup_round(db, w)
        ana, bia = make_player_user(db, "Ana"), make_player_user(db, "Bia")
        ans(db, ana, qs["exp"], {"choice": "sim"})
        ans(db, ana, qs["gols"], {"number": 2})
        ans(db, ana, qs["pe"], {"home": 2, "away": 1})
        ans(db, bia, qs["exp"], {"choice": "nao"})
        ans(db, bia, qs["pe"], {"home": 0, "away": 0})
        m0, m1, m2 = w.matches[1]
        w.finish(m0, 2, 1, w.goals(m0, 2, 1) + [("red_card", "away", m0.away_team_id)])
        w.finish(m1, 1, 0, w.goals(m1, 1, 0))
        w.finish(m2, 0, 0, stable=False)  # ainda sem a reconferência de 2h
        after = m2.finished_at + timedelta(minutes=30)
        assert close_after(db, after)["closed"] == []
        assert w.rounds[1].status == RoundStatus.closing
        m2.stable_at = m2.finished_at + timedelta(hours=2)
        assert close_after(db, after + timedelta(hours=2))["closed"] == [1]
        rnd = w.rounds[1]
        assert rnd.status == RoundStatus.closed  # aguardando "Confirmar e enviar"
        assert {q.status for q in qs.values()} == {QuestionStatus.graded}
        sa = db.scalar(select(RoundScore).where(RoundScore.user_id == ana.id))
        sb = db.scalar(select(RoundScore).where(RoundScore.user_id == bia.id))
        assert (sa.points, sa.correct_count, sa.exact_score_hits) == (10 + 10 + 25, 3, 1)
        assert (sb.points, sb.rank, sa.rank) == (0, 2, 1)
        review = db.scalar(select(EmailLog).where(EmailLog.template == "review_summary"))
        assert review.to_address == admin.email
        assert any("Flamengo" in q["correct"] or "x" in q["correct"] for q in review.context["questions"])

    def test_confirm_and_send_results_email(self, db, w, admin, outbox):
        qs = self.setup_round(db, w)
        ana = make_player_user(db, "Ana")
        semmail = make_player_user(db, "Sem Email")
        semmail.marketing_opt_in = False
        ans(db, ana, qs["pe"], {"home": 2, "away": 1})
        ans(db, semmail, qs["exp"], {"choice": "sim"})
        for m in w.matches[1]:
            w.finish(m, 2, 1, w.goals(m, 2, 1))
        close_after(db, w.matches[1][-1].stable_at + timedelta(minutes=1))
        n = closing.send_results(db, admin, w.rounds[1])
        assert n == 2 and w.rounds[1].status == RoundStatus.results_sent
        msgs = [m for m in outbox() if "Seu resultado" in m.subject]
        assert len(msgs) == 1  # quem se descadastrou não recebe (e-mail não essencial)
        html = msgs[0].html
        assert "25 ponto(s)" in html and "Gabarito" in html and "Top 10 geral" in html
        assert "1º lugar" in html and "Descadastrar" in html
        with pytest.raises(AppError):
            closing.send_results(db, admin, w.rounds[1])  # não envia duas vezes

    def test_auto_send_when_configured(self, db, w, monkeypatch):
        from app.core.config import get_settings
        qs = self.setup_round(db, w)
        ans(db, make_player_user(db, "Ana"), qs["exp"], {"choice": "sim"})
        for m in w.matches[1]:
            w.finish(m, 1, 0, w.goals(m, 1, 0))
        t = w.matches[1][-1].stable_at + timedelta(minutes=1)
        close_after(db, t)
        assert close_after(db, t + timedelta(hours=10))["auto_sent"] == []  # padrão: nunca envia sozinho
        monkeypatch.setattr(get_settings(), "results_auto_send_hours", 6)
        assert close_after(db, t + timedelta(hours=7))["auto_sent"] == [1]


# ------------------------------------------------------------------ jogos adiados


class TestPostponed:
    def test_round_closes_without_postponed_match_and_defers_specific_questions(self, db, w, admin):
        w.snapshot(1)
        m0, m1, m2 = w.matches[1]
        q_round = w.question(1, "mandantes_vencem", "home")
        q_exact = w.question(1, "placar_exato", match_id=m2.id)
        ana = make_player_user(db, "Ana")
        ans(db, ana, q_round, {"number": 2})
        ans(db, ana, q_exact, {"home": 1, "away": 1})
        w.finish(m0, 1, 0, w.goals(m0, 1, 0))
        w.finish(m1, 3, 0, w.goals(m1, 3, 0))
        m2.status, m2.kickoff_at = MatchStatus.postponed, None
        sync.recompute_effective_rounds(db, w.season)
        assert close_after(db, m1.stable_at + timedelta(minutes=5))["closed"] == [1]
        rm = db.get(RoundMatch, (w.rounds[1].id, m2.id))
        assert rm.excluded_at is not None
        assert q_round.status == QuestionStatus.graded and q_round.correct_answer == {"number": 2}  # sem o adiado
        assert q_exact.status == QuestionStatus.deferred and q_exact.credited_round_id is None
        assert db.scalar(select(EmailLog).where(EmailLog.template == "postponed_notice")) is not None
        # as respostas continuam travadas no prazo original
        with freeze_time(m1.stable_at + timedelta(days=1)):
            with pytest.raises(AppError):
                answers.submit(db, ana, q_exact.id, {"home": 0, "away": 0})

    def _postpone_and_close_r1(self, db, w):
        w.snapshot(1)
        m0, m1, m2 = w.matches[1]
        q_exact = w.question(1, "placar_exato", match_id=m2.id)
        q_round = w.question(1, "expulsoes", "1")
        ana, bia = make_player_user(db, "Ana"), make_player_user(db, "Bia")
        ans(db, ana, q_exact, {"home": 2, "away": 2})
        ans(db, bia, q_exact, {"home": 1, "away": 0})
        ans(db, ana, q_round, {"choice": "nao"})
        w.finish(m0, 1, 0, w.goals(m0, 1, 0))
        w.finish(m1, 0, 0)
        m2.status, m2.kickoff_at = MatchStatus.postponed, None
        sync.recompute_effective_rounds(db, w.season)
        close_after(db, m1.stable_at + timedelta(minutes=5))
        return m2, q_exact, ana, bia

    def test_rescheduled_before_b_draft_enters_round_b_and_credits_points(self, db, w, admin):
        m2, q_exact, ana, bia = self._postpone_and_close_r1(db, w)
        # nova data: no meio da janela da Rodada 3
        m2.status, m2.kickoff_at = MatchStatus.scheduled, w.m(3, 0).kickoff_at + timedelta(hours=1)
        for m in sync.recompute_effective_rounds(db, w.season):
            sync._on_effective_round_changed(db, m)
        r3 = w.rounds[3]
        assert m2.effective_round_id == r3.id
        assert q_exact.credited_round_id == r3.id
        moved = db.scalar(select(AuditLog).where(AuditLog.action == "question.credit_moved"))
        assert moved.after == {"credited_round_id": r3.id}
        # rascunho da R3 ainda não gerado: o jogo entra nas perguntas gerais da R3 (4 jogos)
        w.snapshot(3)
        assert len(db.scalars(select(RoundMatch).where(RoundMatch.round_id == r3.id)).all()) == 4
        q3 = w.question(3, "mandantes_vencem", "home")
        assert q3.params["max"] == 4
        # o jogo é disputado e estabiliza: a pendente é corrigida e credita na R3
        w.finish(m2, 2, 2, w.goals(m2, 2, 2))
        closing.grade_ready_deferred(db)
        assert q_exact.status == QuestionStatus.graded
        a = db.scalar(select(Answer).where(Answer.user_id == ana.id, Answer.question_id == q_exact.id))
        assert a.is_correct and a.points_awarded == 25 and a.value == {"home": 2, "away": 2}
        # fecha R3: os 25 pontos entram na R3 (não na R1)
        ans(db, bia, q3, {"number": 0})
        for m in w.matches[3]:
            w.finish(m, 0, 1, w.goals(m, 0, 1))
        close_after(db, max(m.stable_at for m in w.matches[3] + [m2]) + timedelta(minutes=1))
        assert w.rounds[3].status == RoundStatus.closed
        r1_ana = db.scalar(select(RoundScore).where(RoundScore.round_id == w.rounds[1].id,
                                                    RoundScore.user_id == ana.id))
        r3_ana = db.scalar(select(RoundScore).where(RoundScore.round_id == r3.id, RoundScore.user_id == ana.id))
        assert r1_ana.points == 10 and r3_ana.points == 25  # R1: só a pergunta geral; os 25 vão para a R3
        assert q3.correct_answer == {"number": 0}  # 4 jogos, nenhum mandante venceu
        ctx = closing.results_context(db, r3, ana, r3_ana, [])
        assert ctx["pending"][0]["origin_round"] == 1 and ctx["pending"][0]["correct_flag"]

    def test_rescheduled_after_b_draft_does_not_enter_general_questions(self, db, w):
        w.snapshot(2)  # rascunho da R2 já gerado antes da remarcação
        m2, q_exact, ana, _ = self._postpone_and_close_r1(db, w)
        m2.status, m2.kickoff_at = MatchStatus.scheduled, w.m(2, 1).kickoff_at
        for m in sync.recompute_effective_rounds(db, w.season):
            sync._on_effective_round_changed(db, m)
        assert q_exact.credited_round_id == w.rounds[2].id
        in_r2 = db.scalars(select(RoundMatch.match_id).where(RoundMatch.round_id == w.rounds[2].id)).all()
        assert m2.id not in in_r2 and len(in_r2) == 3

    def test_cancelled_match_voids_questions(self, db, w):
        m2, q_exact, _, _ = self._postpone_and_close_r1(db, w)
        m2.status = MatchStatus.cancelled
        for m in sync.recompute_effective_rounds(db, w.season) or [m2]:
            sync._on_effective_round_changed(db, m)
        assert q_exact.status == QuestionStatus.void and "cancelado" in q_exact.void_reason

    def test_no_date_until_season_end_voids(self, db, w):
        m2, q_exact, _, _ = self._postpone_and_close_r1(db, w)
        for r in (2, 3):
            w.snapshot(r)
            w.question(r, "expulsoes", "1")
            for m in w.matches[r]:
                w.finish(m, 1, 1, w.goals(m, 1, 1))
        close_after(db, w.matches[3][-1].stable_at + timedelta(minutes=1))
        assert w.rounds[3].status == RoundStatus.closed
        assert q_exact.status == QuestionStatus.void and "fim do campeonato" in q_exact.void_reason

    def test_played_after_b_results_sent_reopens_b_for_supplement(self, db, w, admin):
        w.snapshot(2)  # rascunho da R2 gerado antes da remarcação: o jogo não entra nas gerais da R2
        m2, q_exact, ana, _ = self._postpone_and_close_r1(db, w)
        m2.status, m2.kickoff_at = MatchStatus.scheduled, w.m(2, 2).kickoff_at + timedelta(days=1)
        for m in sync.recompute_effective_rounds(db, w.season):
            sync._on_effective_round_changed(db, m)
        assert q_exact.credited_round_id == w.rounds[2].id
        q2 = w.question(2, "expulsoes", "1")
        ans(db, ana, q2, {"choice": "nao"})
        for m in w.matches[2]:
            w.finish(m, 0, 0)
        # o jogo remarcado ainda não estabilizou quando a R2 fecha
        w.finish(m2, 1, 0, w.goals(m2, 1, 0), stable=False)
        close_after(db, w.matches[2][-1].stable_at + timedelta(minutes=1))
        closing.send_results(db, admin, w.rounds[2])
        assert w.rounds[2].status == RoundStatus.results_sent
        m2.stable_at = m2.finished_at + timedelta(hours=2)
        close_after(db, m2.stable_at + timedelta(minutes=1))
        assert q_exact.status == QuestionStatus.graded
        assert w.rounds[2].status == RoundStatus.closed and w.rounds[2].results_version == 1
        closing.send_results(db, admin, w.rounds[2])  # complemento após nova confirmação


# ------------------------------------------------------------------ ranking e correções


class TestRankingAndCorrections:
    def test_tie_breakers(self, db, w):
        w.snapshot(1)
        m0 = w.m(1, 0)
        q_pe = w.question(1, "placar_exato", match_id=m0.id)
        q_a = w.question(1, "expulsoes", "1")
        q_b = w.question(1, "mandantes_vencem", "home")
        q_pe.points = 20  # placar exato (1 acerto) = 20 pontos = duas perguntas de 10 (2 acertos)
        first, second, third, fourth = (make_player_user(db, n) for n in ("Velho", "Exato", "Dois", "Novo"))
        ans(db, first, q_a, {"choice": "nao"})
        ans(db, first, q_b, {"number": 3})
        ans(db, second, q_pe, {"home": 1, "away": 0})
        ans(db, third, q_a, {"choice": "nao"})
        ans(db, third, q_b, {"number": 3})
        ans(db, fourth, q_pe, {"home": 1, "away": 0})
        for m in w.matches[1]:
            w.finish(m, 1, 0, w.goals(m, 1, 0))
        close_after(db, w.matches[1][-1].stable_at + timedelta(minutes=1))
        ranking = [s.user_id for s in db.scalars(select(SeasonScore).order_by(SeasonScore.rank))]
        # 20 pts cada; 2 acertos > 1 acerto; entre iguais, cadastro mais antigo primeiro
        assert ranking == [first.id, third.id, second.id, fourth.id]

    def _closed(self, db, w):
        w.snapshot(1)
        q = w.question(1, "mandantes_vencem", "home")
        ana, bia = make_player_user(db, "Ana"), make_player_user(db, "Bia")
        ans(db, ana, q, {"number": 3})
        ans(db, bia, q, {"number": 2})
        for m in w.matches[1]:
            w.finish(m, 1, 0, w.goals(m, 1, 0))
        close_after(db, w.matches[1][-1].stable_at + timedelta(minutes=1))
        return q, ana, bia

    def _pts(self, db, user):
        return db.scalar(select(RoundScore.points).where(RoundScore.user_id == user.id))

    def test_void_recalculates(self, db, w, admin):
        q, ana, _ = self._closed(db, w)
        assert self._pts(db, ana) == 10
        corrections.void(db, admin, q, "Erro no enunciado")
        assert q.status == QuestionStatus.void and self._pts(db, ana) == 0
        assert db.scalar(select(AuditLog).where(AuditLog.action == "question.voided")).actor_id == admin.id

    def test_override_answer_recalculates(self, db, w, admin):
        q, ana, bia = self._closed(db, w)
        with freeze_time(w.matches[1][-1].stable_at + timedelta(hours=1)):
            corrections.override_answer(db, admin, q, {"number": 2}, "2 vitórias de mandantes")
        assert (self._pts(db, ana), self._pts(db, bia)) == (0, 10)
        assert q.correct_display == "2 vitórias de mandantes"

    def test_correct_match_result_regrades_and_sync_respects_it(self, db, w, admin):
        q, ana, bia = self._closed(db, w)
        m = w.m(1, 2)
        rounds = corrections.correct_match_result(db, admin, m, 0, 1)
        assert rounds == [w.rounds[1].id]
        assert q.correct_answer == {"number": 2} and (self._pts(db, ana), self._pts(db, bia)) == (0, 10)
        from app.integrations.flashscore.adapter import SummaryDTO
        assert sync.store_summary(db, m, SummaryDTO(m.flashscore_id, "finished", 1, 0, (), None)) is False
        assert (m.home_score, m.away_score) == (0, 1)

    def test_rank_delta_between_rounds(self, db, w):
        w.snapshot(1)
        q1 = w.question(1, "expulsoes", "1")
        ana, bia = make_player_user(db, "Ana"), make_player_user(db, "Bia")
        ans(db, ana, q1, {"choice": "nao"})
        ans(db, bia, q1, {"choice": "sim"})
        for m in w.matches[1]:
            w.finish(m, 0, 0)
        close_after(db, w.matches[1][-1].stable_at + timedelta(minutes=1))
        w.snapshot(2)
        q2 = w.question(2, "placar_exato", match_id=w.m(2, 0).id)
        ans(db, bia, q2, {"home": 3, "away": 3})
        for m in w.matches[2]:
            w.finish(m, 3, 3, w.goals(m, 3, 3))
        close_after(db, w.matches[2][-1].stable_at + timedelta(minutes=1))
        rs = db.scalar(select(RoundScore).where(RoundScore.round_id == w.rounds[2].id,
                                                RoundScore.user_id == bia.id))
        assert (rs.season_rank, rs.season_rank_delta) == (1, 1)  # subiu do 2º para o 1º

    def test_deleting_account_recomputes_ranking(self, db, w):
        from app.services import users
        q, ana, bia = self._closed(db, w)
        ana.password_hash = users.hash_password("Senha#Forte1")
        users.delete_account(db, ana, "Senha#Forte1")
        assert db.scalar(select(SeasonScore).where(SeasonScore.user_id == bia.id)).rank == 1


def test_generation_uses_effective_round_set(db):
    w = World(db, rounds=2, per_round=3)
    m = w.m(1, 2)
    m.kickoff_at = w.m(2, 0).kickoff_at + timedelta(hours=3)  # remarcado para a semana seguinte
    sync.recompute_effective_rounds(db, w.season)
    ids = {x.id for x in generation.round_candidate_matches(db, w.rounds[2])}
    assert m.id in ids and m.id not in {x.id for x in generation.round_candidate_matches(db, w.rounds[1])}
