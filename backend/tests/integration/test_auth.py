import re
from datetime import timedelta

import pytest
from freezegun import freeze_time
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import SESSION_COOKIE, verify_password
from app.db.models import AuditLog, EmailLog, User
from app.services import users

PWD = "Craque#2026"


def register(client, email="ana@exemplo.com", name="Ana Torcedora", password=PWD, terms=True):
    return client.post("/api/auth/register", json={"display_name": name, "email": email,
                                                    "password": password, "accept_terms": terms})


def link_token(msg, path):
    m = re.search(rf"{path}\?token=([\w\-]+)", msg.html)
    assert m, msg.html
    return m.group(1)


def signup_and_verify(client, outbox, email="ana@exemplo.com", name="Ana Torcedora"):
    assert register(client, email, name).status_code == 201
    msg = [m for m in outbox() if m.to == email][-1]
    r = client.post("/api/auth/verify-email", json={"token": link_token(msg, "confirmar-email")})
    assert r.status_code == 200
    return r


class TestRegister:
    def test_register_sends_verification_in_portuguese(self, client, outbox, db):
        r = register(client)
        assert r.status_code == 201
        assert "Enviamos um link de confirmação" in r.json()["message"]
        msgs = outbox()
        assert len(msgs) == 1
        assert msgs[0].subject.startswith("Confirme seu e-mail")
        assert "Confirmar e-mail" in msgs[0].html
        user = db.scalar(select(User).where(User.email == "ana@exemplo.com"))
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password(user.password_hash, PWD)
        assert user.terms_accepted_at is not None and user.privacy_version

    def test_terms_required(self, client):
        r = register(client, terms=False)
        assert r.status_code == 400
        assert "Termos de Uso" in r.json()["detail"]

    @pytest.mark.parametrize("pwd,msg", [("curta1", "8 caracteres"), ("12345678", "muito comum"),
                                         ("aaaaaaaa", "muito simples")])
    def test_password_policy(self, client, pwd, msg):
        r = register(client, password=pwd)
        assert r.status_code in (400, 422)
        assert msg in r.text or "Texto muito curto" in r.text

    def test_duplicate_email_does_not_leak(self, client, outbox):
        register(client)
        r = register(client, name="Outro Nome")
        assert r.status_code == 201  # mesma resposta: não revela que o e-mail existe
        assert len(outbox()) == 1

    def test_duplicate_display_name(self, client):
        register(client)
        r = register(client, email="b@exemplo.com", name="ana torcedora")
        assert r.status_code == 409 and "apelido" in r.json()["detail"]

    def test_invalid_email_message_pt(self, client):
        r = register(client, email="nao-e-email")
        assert r.status_code == 422 and r.json()["erros"][0]["mensagem"] == "E-mail inválido."

    def test_signup_rate_limited(self, client, monkeypatch):
        monkeypatch.setattr("app.core.ratelimit.time.time", lambda: 1_800_000_010.0)
        codes = [register(client, email=f"u{i}@ex.com", name=f"Usuario {i}").status_code for i in range(5)]
        assert codes[:3] == [201, 201, 201] and codes[3] == 429

    def test_captcha_enforced_when_configured(self, client, monkeypatch):
        monkeypatch.setattr(get_settings(), "turnstile_secret_key", "segredo")
        r = register(client)
        assert r.status_code == 400 and "robô" in r.json()["detail"]


class TestVerification:
    def test_verify_logs_in_and_token_is_single_use(self, client, outbox):
        register(client)
        token = link_token(outbox()[0], "confirmar-email")
        r = client.post("/api/auth/verify-email", json={"token": token})
        assert r.status_code == 200 and r.json()["user"]["email_verified"] is True
        assert SESSION_COOKIE in r.cookies
        r2 = client.post("/api/auth/verify-email", json={"token": token})
        assert r2.status_code == 400 and "já utilizado" in r2.json()["detail"]

    def test_verify_token_expires(self, client, outbox):
        with freeze_time("2026-11-30 12:00:00"):
            register(client)
            token = link_token(outbox()[0], "confirmar-email")
        with freeze_time("2026-12-03 12:00:00"):
            r = client.post("/api/auth/verify-email", json={"token": token})
        assert r.status_code == 400 and "expirou" in r.json()["detail"]


class TestLogin:
    def test_login_logout_me(self, client, outbox):
        signup_and_verify(client, outbox)
        client.post("/api/auth/logout")
        client.cookies.clear()
        assert client.get("/api/me").status_code == 401
        r = client.post("/api/auth/login", json={"email": "ANA@exemplo.com", "password": PWD})
        assert r.status_code == 200
        assert client.get("/api/me").json()["user"]["display_name"] == "Ana Torcedora"

    def test_wrong_password_generic_message(self, client, outbox):
        signup_and_verify(client, outbox)
        r1 = client.post("/api/auth/login", json={"email": "ana@exemplo.com", "password": "errada123"})
        r2 = client.post("/api/auth/login", json={"email": "ninguem@exemplo.com", "password": "errada123"})
        assert r1.status_code == r2.status_code == 401
        assert r1.json()["detail"] == r2.json()["detail"] == "E-mail ou senha incorretos."

    def test_login_rate_limit_per_ip(self, client, monkeypatch):
        monkeypatch.setattr("app.core.ratelimit.time.time", lambda: 1_800_000_010.0)  # sem virar o minuto
        codes = [client.post("/api/auth/login", json={"email": "x@ex.com", "password": "abc"}).status_code
                 for _ in range(7)]
        assert codes[:5] == [401] * 5 and codes[5] == 429

    def test_account_lockout_after_failures(self, db):
        db.add(User(display_name="Bia", email="bia@ex.com", password_hash=users.hash_password(PWD),
                    terms_accepted_at=users.now(), privacy_version="x"))
        db.flush()
        for _ in range(get_settings().login_lockout_failures):
            with pytest.raises(users.AppError):
                users.authenticate(db, "bia@ex.com", "errada!!")
        with pytest.raises(users.AppError, match="bloqueada"):
            users.authenticate(db, "bia@ex.com", PWD)  # nem a senha certa entra durante o bloqueio
        u = db.scalar(select(User).where(User.email == "bia@ex.com"))
        u.locked_until = users.now() - timedelta(seconds=1)
        assert users.authenticate(db, "bia@ex.com", PWD).id == u.id

    def test_unverified_user_cannot_play(self, client, db):
        from app.api.deps import verified_user
        register(client)
        u = db.scalar(select(User).where(User.email == "ana@exemplo.com"))
        with pytest.raises(users.AppError, match="Confirme seu e-mail"):
            verified_user(u)

    def test_csrf_foreign_origin_blocked(self, client):
        r = client.post("/api/auth/login", json={"email": "a@b.com", "password": "x"},
                        headers={"Origin": "https://site-malicioso.com"})
        assert r.status_code == 403


class TestPasswordReset:
    def test_full_reset_flow_invalidates_old_sessions(self, client, outbox):
        signup_and_verify(client, outbox)
        old_cookie = client.cookies.get(SESSION_COOKIE)
        r = client.post("/api/auth/forgot-password", json={"email": "ana@exemplo.com"})
        assert "Se houver uma conta" in r.json()["message"]
        token = link_token([m for m in outbox() if "Redefini" in m.subject][-1], "redefinir-senha")
        r = client.post("/api/auth/reset-password", json={"token": token, "password": "NovaSenha#99"})
        assert r.status_code == 200
        assert client.post("/api/auth/reset-password",
                           json={"token": token, "password": "OutraSenha#1"}).status_code == 400
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, old_cookie)
        assert client.get("/api/me").status_code == 401  # sessão antiga derrubada
        client.cookies.clear()
        assert client.post("/api/auth/login", json={"email": "ana@exemplo.com",
                                                    "password": "NovaSenha#99"}).status_code == 200

    def test_reset_token_expires(self, client, outbox):
        signup_and_verify(client, outbox)
        with freeze_time("2026-11-30 12:00:00"):
            client.post("/api/auth/forgot-password", json={"email": "ana@exemplo.com"})
            token = link_token([m for m in outbox() if "Redefini" in m.subject][-1], "redefinir-senha")
        with freeze_time("2026-11-30 13:01:00"):
            r = client.post("/api/auth/reset-password", json={"token": token, "password": "NovaSenha#99"})
        assert r.status_code == 400 and "expirou" in r.json()["detail"]

    def test_unknown_email_same_response_no_email(self, client, outbox):
        r = client.post("/api/auth/forgot-password", json={"email": "fantasma@exemplo.com"})
        assert r.status_code == 200 and outbox() == []


class TestLgpd:
    def test_export_and_delete_account(self, client, outbox, db):
        signup_and_verify(client, outbox)
        data = client.get("/api/me/export").json()
        assert data["cadastro"]["email"] == "ana@exemplo.com"
        r = client.request("DELETE", "/api/me", json={"password": PWD, "confirm": "excluir"})
        assert r.status_code == 200
        assert db.scalar(select(User).where(User.email == "ana@exemplo.com")) is None
        assert db.scalar(select(AuditLog).where(AuditLog.action == "user.deleted")) is not None
        assert any("excluída" in m.subject for m in outbox())
        assert client.get("/api/me").status_code == 401

    def test_delete_requires_password_and_confirmation(self, client, outbox):
        signup_and_verify(client, outbox)
        assert client.request("DELETE", "/api/me", json={"password": PWD, "confirm": "sim"}).status_code == 400
        assert client.request("DELETE", "/api/me", json={"password": "errada", "confirm": "EXCLUIR"}).status_code == 401


class TestEmailQueue:
    def test_unsubscribe_skips_non_essential_only(self, client, outbox, db):
        from app.core.security import create_unsubscribe_token
        from app.services.emails import queue_email
        signup_and_verify(client, outbox)
        u = db.scalar(select(User).where(User.email == "ana@exemplo.com"))
        queue_email(db, template="round_published", to=u.email, user=u, context={
            "display_name": u.display_name, "round_number": 38, "first_kickoff": "02/12 21:30", "link": "x"})
        sent = outbox()[-1]
        assert "Descadastrar" in sent.html and "List-Unsubscribe" in sent.headers
        r = client.get(f"/api/email/unsubscribe?token={create_unsubscribe_token(u.id)}")
        assert r.status_code == 200 and "não receberá mais" in r.text
        n = len(outbox())
        queue_email(db, template="round_published", to=u.email, user=u, context={
            "display_name": u.display_name, "round_number": 39, "first_kickoff": "x", "link": "x"})
        users.request_password_reset(db, u.email)  # essencial continua indo
        msgs = outbox()
        assert len(msgs) == n + 1 and "Redefini" in msgs[-1].subject
        assert db.scalar(select(EmailLog).where(EmailLog.status == "skipped")) is not None

    def test_dedupe_key(self, db):
        from app.services.emails import queue_email
        a = queue_email(db, template="admin_alert", to="a@b.com", context={"title": "t", "message": "m", "link": ""},
                        dedupe_key="k1")
        b = queue_email(db, template="admin_alert", to="a@b.com", context={"title": "t", "message": "m", "link": ""},
                        dedupe_key="k1")
        assert a is not None and b is None

    def test_provider_failure_retried_then_failed(self, db, monkeypatch):
        from app.email import providers
        from app.services.emails import MAX_ATTEMPTS, flush_queue, queue_email

        class Boom(providers.EmailProvider):
            def send(self, msg):
                raise RuntimeError("SMTP fora do ar")
        monkeypatch.setattr("app.services.emails.get_provider", lambda: Boom())
        row = queue_email(db, template="admin_alert", to="a@b.com", context={"title": "t", "message": "m", "link": ""})
        for _ in range(MAX_ATTEMPTS):
            flush_queue(db, sleep=lambda s: None)
        assert row.status == "failed" and row.attempts == MAX_ATTEMPTS and "SMTP" in row.error

    def test_rate_respected(self, db):
        from app.services.emails import flush_queue, queue_email
        for i in range(3):
            queue_email(db, template="admin_alert", to=f"{i}@b.com", context={"title": "t", "message": "m", "link": ""})
        sleeps = []
        flush_queue(db, sleep=sleeps.append)
        assert sleeps == [1 / get_settings().email_rate_per_second] * 2


def test_single_admin(db):
    users.create_admin(db, email="dono@ex.com", display_name="Dono", password="AdminForte#1")
    with pytest.raises(users.AppError, match="único admin"):
        users.create_admin(db, email="outro@ex.com", display_name="Outro", password="AdminForte#1")
