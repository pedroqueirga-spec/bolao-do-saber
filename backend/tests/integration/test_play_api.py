from datetime import timedelta

from freezegun import freeze_time

from app.services import closing
from tests.integration.builders import World
from tests.integration.conftest import make_player_user


def login(client, user):
    r = client.post("/api/auth/login", json={"email": user.email, "password": "Senha#Forte1"})
    assert r.status_code == 200


def test_play_flow_via_api(client, db):
    w = World(db, rounds=2, per_round=3)
    w.snapshot(1)
    q_exp = w.question(1, "expulsoes", "1")
    q_pe = w.question(1, "placar_exato", match_id=w.m(1, 2).id)
    q_art = w.question(1, "artilheiro_rodada", "0")
    ana = make_player_user(db, "Ana Clara")
    before = w.m(1, 0).kickoff_at - timedelta(hours=1)
    with freeze_time(before):
        login(client, ana)
        cur = client.get("/api/rounds/current").json()
        assert cur["round"]["number"] == 1 and cur["round"]["status_label"] == "Aberta"
        assert [q["state"] for q in cur["questions"]] == ["aberta"] * 3
        assert cur["questions"][0]["seconds_to_lock"] == 3600
        p = w.players[w.m(1, 0).home_team_id]
        r = client.post("/api/answers", json={"answers": [
            {"question_id": q_exp.id, "value": {"choice": "sim"}},
            {"question_id": q_pe.id, "value": {"home": 2, "away": 0}},
            {"question_id": q_art.id, "value": {"player_id": p.id}},
        ]}).json()
        assert all(x["ok"] for x in r["results"]) and "3 resposta(s)" in r["message"]
    with freeze_time(w.m(1, 0).kickoff_at + timedelta(minutes=5)):
        login(client, ana)
        r = client.post("/api/answers", json={"answers": [
            {"question_id": q_exp.id, "value": {"choice": "nao"}},          # travada (rodada)
            {"question_id": q_pe.id, "value": {"home": 3, "away": 0}},      # ainda aberta (jogo 3)
        ]}).json()
        assert [x["ok"] for x in r["results"]] == [False, True]
        assert "Prazo encerrado" in r["results"][0]["message"]
        rnd = client.get("/api/rounds/1").json()
        states = {q["id"]: q["state"] for q in rnd["questions"]}
        assert states[q_exp.id] == "travada" and states[q_pe.id] == "aberta"
        mine = {q["id"]: q["my_answer_display"] for q in rnd["questions"]}
        assert mine[q_pe.id] == "3 x 0" and "Atacante" in mine[q_art.id]
    for m in w.matches[1]:
        w.finish(m, 3, 0, w.goals(m, 3, 0) + [("red_card", "home", m.home_team_id)])
    with freeze_time(w.matches[1][-1].stable_at + timedelta(minutes=1)):
        closing.run_closing(db)
        login(client, ana)
        rnd = client.get("/api/rounds/1").json()
        assert {q["state"] for q in rnd["questions"]} == {"corrigida"}
        assert all(q["correct_display"] for q in rnd["questions"])
        assert rnd["my_points"] == 10 + 25 + 15
        hist = client.get("/api/me/history").json()
        assert hist["total_points"] == 50 and hist["rounds"][0]["rank"] == 1
        rk = client.get("/api/ranking", params={"q": "ana"}).json()
        assert rk["total"] == 1 and rk["items"][0]["display_name"] == "Ana Clara"
        assert client.get("/api/ranking", params={"q": "zzz"}).json()["total"] == 0
        rr = client.get("/api/ranking/rodada/1").json()
        assert rr["items"][0]["points"] == 50


def test_round_not_public_before_publish(client, db):
    w = World(db, rounds=1, per_round=3)
    w.snapshot(1)
    r = client.get("/api/rounds/1").json()
    assert r["questions"] == [] and r["round"]["status_label"] == "Em preparação"


def test_unverified_user_blocked_by_api(client, db):
    w = World(db, rounds=1, per_round=3)
    w.snapshot(1)
    q = w.question(1, "expulsoes", "1")
    u = make_player_user(db, "Sem Confirmar", verified=False)
    login(client, u)
    r = client.post("/api/answers", json={"answers": [{"question_id": q.id, "value": {"choice": "sim"}}]})
    assert r.status_code == 403 and "Confirme seu e-mail" in r.json()["detail"]


def test_rules_endpoint(client, season_db):
    r = client.get("/api/rules").json()
    assert r["questions_per_round"] == 10 and any(p["points"] == 25 for p in r["points"])


def test_current_round_is_next_upcoming_when_nothing_published(client, db):
    w = World(db, rounds=3, per_round=3)
    w.snapshot(2)
    with freeze_time(w.m(1, 2).kickoff_at + timedelta(days=1)):  # R1 já passou, R2 em preparação
        r = client.get("/api/rounds/current").json()
    assert r["round"]["number"] == 2 and r["round"]["status_label"] == "Em preparação"
