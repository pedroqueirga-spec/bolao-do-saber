"""Fluxo de aprovação (seção 5)."""
from datetime import timedelta

import pytest
from freezegun import freeze_time
from sqlalchemy import select

from app.core.errors import AppError
from app.db.models import AuditLog, EmailLog, Question, QuestionStatus, RoundStatus
from app.services import lifecycle, review
from tests.integration.conftest import make_player_user, round_n

BEFORE_R38 = "2026-11-28 12:00:00"  # R38 começa 02/12 21:30 (Brasília)


@pytest.fixture
def r38(season_db):
    with freeze_time(BEFORE_R38):
        rnd = lifecycle.maybe_generate_draft(season_db)
    assert rnd is not None and rnd.number == 38
    return rnd


def qs(db, rnd, status=None):
    stmt = select(Question).where(Question.round_id == rnd.id)
    if status:
        stmt = stmt.where(Question.status == status)
    return db.scalars(stmt.order_by(Question.position)).all()


def test_draft_generated_5_days_before_and_admin_emailed(season_db, admin):
    with freeze_time("2026-11-27 12:00:00"):  # 5 dias e meio antes: ainda não
        assert lifecycle.maybe_generate_draft(season_db) is None
    with freeze_time(BEFORE_R38):
        rnd = lifecycle.maybe_generate_draft(season_db)
        assert lifecycle.maybe_generate_draft(season_db) is None  # não gera duas vezes
    assert rnd.status == RoundStatus.in_review
    mail = season_db.scalar(select(EmailLog).where(EmailLog.template == "draft_ready"))
    assert mail.to_address == admin.email and mail.context["round_number"] == 38
    assert len(qs(season_db, rnd)) == 10


def test_publish_requires_exactly_ten_approved(season_db, admin, r38):
    questions = qs(season_db, r38)
    with freeze_time(BEFORE_R38):
        for q in questions[:9]:
            review.approve(season_db, admin, q)
        st = review.publish_state(season_db, r38)
        assert not st["can_publish"] and "agora: 9" in st["reasons"][0]
        with pytest.raises(AppError, match="exatamente 10"):
            review.publish(season_db, admin, r38)
        review.approve(season_db, admin, questions[9])
        assert review.publish_state(season_db, r38)["can_publish"]
        manual = review.create_manual(season_db, admin, r38, "expulsoes",
                                      next(v["variant"] for t in review.manual_options(season_db, r38)
                                           if t["template_key"] == "expulsoes" for v in t["variants"] if not v["used"]))
        review.approve(season_db, admin, manual)
        assert not review.publish_state(season_db, r38)["can_publish"]  # 11 aprovadas
        review.reject(season_db, admin, manual, replace=False)
        review.publish(season_db, admin, r38)
    assert r38.status == RoundStatus.published
    assert [q.position for q in qs(season_db, r38, QuestionStatus.published)] == list(range(1, 11))


def test_never_publishes_alone_but_reminds(season_db, admin, r38):
    with freeze_time("2026-12-02 00:00:00"):  # 24h30 antes: ainda não
        assert lifecycle.run_lifecycle(season_db, fs=object())["reminders"] == 0
    with freeze_time("2026-12-02 01:00:00"):  # < 24h do 1º jogo (03/12 00:30 UTC)
        res = lifecycle.run_lifecycle(season_db, fs=object())
        assert res["reminders"] == 1
        assert lifecycle.run_lifecycle(season_db, fs=object())["reminders"] == 0
    assert r38.status == RoundStatus.in_review  # continua não publicada
    mail = season_db.scalar(select(EmailLog).where(EmailLog.template == "approval_reminder"))
    assert mail.context["approved"] == 0


def test_edit_resets_approval_and_is_audited(season_db, admin, r38):
    q = next(q for q in qs(season_db, r38) if q.options)
    review.approve(season_db, admin, q)
    value = q.options[0]["value"]
    review.edit(season_db, admin, q, statement="Enunciado editado pelo admin?", points=12,
                option_labels={value: "Rótulo novo"})
    assert q.status == QuestionStatus.draft and q.points == 12 and q.options[0]["label"] == "Rótulo novo"
    log = season_db.scalar(select(AuditLog).where(AuditLog.action == "question.edited"))
    assert log.actor_id == admin.id
    assert log.after["statement"] == "Enunciado editado pelo admin?" and "statement" in log.before
    with pytest.raises(AppError, match="renomear"):
        review.edit(season_db, admin, q, option_labels={"valor-inventado": "x"})
    with pytest.raises(AppError, match="entre 1 e 100"):
        review.edit(season_db, admin, q, points=0)


def test_reject_replaces_with_new_question_same_position(season_db, admin, r38):
    q = qs(season_db, r38)[3]
    new = review.reject(season_db, admin, q)
    assert q.status == QuestionStatus.rejected
    assert new.position == 4 and new.statement != q.statement
    assert new.statement not in {x.statement for x in qs(season_db, r38) if x.id != new.id}


def test_publish_emails_only_verified_participants(season_db, admin, r38):
    make_player_user(season_db, "Torcedor Um")
    make_player_user(season_db, "Torcedor Dois", verified=False)
    with freeze_time(BEFORE_R38):
        for q in qs(season_db, r38):
            review.approve(season_db, admin, q)
        review.publish(season_db, admin, r38)
    mails = season_db.scalars(select(EmailLog).where(EmailLog.template == "round_published")).all()
    assert {m.to_address for m in mails} == {"torcedorum@ex.com", admin.email}
    assert mails[0].essential is False  # respeita descadastro
    assert season_db.scalar(select(AuditLog).where(AuditLog.action == "round.published")).actor_id == admin.id


def test_cannot_publish_after_round_started(season_db, admin, r38):
    for q in qs(season_db, r38):
        review.approve(season_db, admin, q)
    with freeze_time(r38.first_kickoff + timedelta(minutes=1)):
        with pytest.raises(AppError, match="já começou"):
            review.publish(season_db, admin, r38)


def test_no_edits_after_publish(season_db, admin, r38):
    with freeze_time(BEFORE_R38):
        for q in qs(season_db, r38):
            review.approve(season_db, admin, q)
        review.publish(season_db, admin, r38)
    with pytest.raises(AppError, match="já foi publicada"):
        review.edit(season_db, admin, qs(season_db, r38)[0], statement="Mudança tardia?")


class TestAdminApi:
    def test_requires_admin(self, client, season_db):
        assert client.get("/api/admin/rounds").status_code == 401
        make_player_user(season_db, "Comum")
        client.post("/api/auth/login", json={"email": "comum@ex.com", "password": "Senha#Forte1"})
        assert client.get("/api/admin/rounds").status_code == 403

    @freeze_time(BEFORE_R38)
    def test_full_flow_via_api(self, client, admin, season_db, r38):
        from tests.integration.conftest import ADMIN_PWD
        c = client
        c.post("/api/auth/login", json={"email": admin.email, "password": ADMIN_PWD})
        detail = c.get(f"/api/admin/rounds/{r38.id}").json()
        assert len(detail["questions"]) == 10 and detail["publish"]["can_publish"] is False
        assert len(detail["matches"]) == 10
        first = detail["questions"][0]
        r = c.post(f"/api/admin/questions/{first['id']}/reject", json={"replace": True}).json()
        assert r["replacement"]["position"] == first["position"]
        detail = c.get(f"/api/admin/rounds/{r38.id}").json()
        for q in detail["questions"]:
            assert c.post(f"/api/admin/questions/{q['id']}/approve").status_code == 200
        prev = c.get(f"/api/admin/rounds/{r38.id}/preview").json()
        assert len(prev["questions"]) == 10 and "correct_display" not in prev["questions"][0]
        r = c.post(f"/api/admin/rounds/{r38.id}/publish")
        assert r.status_code == 200 and "publicada" in r.json()["message"]
        actions = [a["action"] for a in c.get("/api/admin/audit").json()["items"]]
        assert "round.published" in actions and "question.rejected" in actions

    def test_aliases_via_api(self, admin_client, season_db, fs):
        from app.services import catalog
        catalog.import_squads(season_db, fs)
        res = admin_client.get("/api/admin/players", params={"q": "hulk"}).json()["results"]
        hulk = res[0]
        assert hulk["team"] == "Fluminense"
        r = admin_client.post(f"/api/admin/players/{hulk['id']}/aliases", json={"alias": "Incrível Hulk"})
        assert r.status_code == 201
        assert admin_client.post("/api/players/resolve", json={"text": "incrivel hulk"}).json()["status"] == "ok"
