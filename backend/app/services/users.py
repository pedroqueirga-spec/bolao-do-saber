"""Cadastro, confirmação, login, recuperação de senha e exclusão (LGPD)."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    hash_password, hash_token, needs_rehash, new_token, password_problem, verify_password,
)
from app.core.timeutil import now
from app.db.models import Answer, AuthToken, Role, RoundScore, SeasonScore, TokenKind, User
from app.services.audit import audit
from app.services.emails import queue_email

_NAME_RE = re.compile(r"^[\wÀ-ÿ .\-]{3,30}$")
GENERIC_LOGIN_ERROR = "E-mail ou senha incorretos."

# hash fixo para gastar o mesmo tempo quando o e-mail não existe (evita enumeração por tempo)
_DUMMY_HASH = hash_password("senha-ficticia-para-tempo-constante")


def validate_display_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name or "").strip()
    if not _NAME_RE.match(name):
        raise AppError("O apelido deve ter de 3 a 30 caracteres (letras, números, espaço, ponto, hífen ou _).")
    return name


def _issue_token(db: Session, user: User, kind: TokenKind, ttl: timedelta) -> str:
    # invalida tokens anteriores do mesmo tipo (uso único)
    db.execute(delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.kind == kind,
                                       AuthToken.used_at.is_(None)))
    raw, h = new_token()
    db.add(AuthToken(user_id=user.id, kind=kind, token_hash=h, expires_at=now() + ttl))
    db.flush()
    return raw


def _consume_token(db: Session, raw: str, kind: TokenKind) -> User:
    tok = db.scalar(select(AuthToken).where(AuthToken.token_hash == hash_token(raw or ""),
                                            AuthToken.kind == kind).with_for_update())
    if tok is None or tok.used_at is not None:
        raise AppError("Link inválido ou já utilizado.", 400, "token_invalido")
    if tok.expires_at < now():
        raise AppError("Este link expirou. Peça um novo.", 400, "token_expirado")
    tok.used_at = now()
    user = db.get(User, tok.user_id)
    if user is None or user.deleted_at is not None:
        raise AppError("Link inválido ou já utilizado.", 400, "token_invalido")
    return user


def send_verification(db: Session, user: User) -> None:
    s = get_settings()
    raw = _issue_token(db, user, TokenKind.verify_email, timedelta(hours=s.verify_token_ttl_hours))
    queue_email(db, template="verify_email", to=user.email, user=user, context={
        "display_name": user.display_name, "ttl_hours": s.verify_token_ttl_hours,
        "link": f"{s.public_base_url}/confirmar-email?token={raw}",
    })


def find_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.strip().lower(),
                                        User.deleted_at.is_(None)))


def register(db: Session, *, display_name: str, email: str, password: str, accept_terms: bool) -> User | None:
    """Cria a conta e envia a confirmação. Se o e-mail já existir, não revela isso:
    devolve None (a API responde com a mesma mensagem genérica)."""
    s = get_settings()
    if not accept_terms:
        raise AppError("É preciso aceitar os Termos de Uso e a Política de Privacidade.")
    display_name = validate_display_name(display_name)
    email = email.strip().lower()
    problem = password_problem(password, email)
    if problem:
        raise AppError(problem)
    if find_by_email(db, email):
        return None
    if db.scalar(select(User).where(func.lower(User.display_name) == display_name.lower())):
        raise AppError("Esse apelido já está em uso. Escolha outro.", 409, "apelido_em_uso")
    user = User(display_name=display_name, email=email, password_hash=hash_password(password),
                terms_accepted_at=now(), privacy_version=s.privacy_policy_version)
    db.add(user)
    db.flush()
    send_verification(db, user)
    return user


def verify_email(db: Session, raw: str) -> User:
    user = _consume_token(db, raw, TokenKind.verify_email)
    if user.email_verified_at is None:
        user.email_verified_at = now()
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    s = get_settings()
    user = find_by_email(db, email)
    if user is None:
        verify_password(_DUMMY_HASH, password)
        raise AppError(GENERIC_LOGIN_ERROR, 401, "credenciais")
    if user.locked_until and user.locked_until > now():
        raise AppError("Conta temporariamente bloqueada por excesso de tentativas. Tente mais tarde "
                       "ou redefina sua senha.", 429, "bloqueada")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= s.login_lockout_failures:
            user.locked_until = now() + timedelta(minutes=s.login_lockout_minutes)
            user.failed_logins = 0
        db.flush()
        raise AppError(GENERIC_LOGIN_ERROR, 401, "credenciais")
    user.failed_logins = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def request_password_reset(db: Session, email: str) -> None:
    """Sempre "sucesso" para quem chama (não revela se o e-mail existe)."""
    s = get_settings()
    user = find_by_email(db, email)
    if user is None:
        return
    raw = _issue_token(db, user, TokenKind.reset_password, timedelta(minutes=s.reset_token_ttl_minutes))
    queue_email(db, template="reset_password", to=user.email, user=user, context={
        "display_name": user.display_name, "ttl_minutes": s.reset_token_ttl_minutes,
        "link": f"{s.public_base_url}/redefinir-senha?token={raw}",
    })


def reset_password(db: Session, raw: str, new_password: str) -> User:
    user = _consume_token(db, raw, TokenKind.reset_password)
    problem = password_problem(new_password, user.email)
    if problem:
        raise AppError(problem)
    user.password_hash = hash_password(new_password)
    user.session_version += 1  # derruba sessões abertas
    user.failed_logins = 0
    user.locked_until = None
    if user.email_verified_at is None:  # o link chegou no e-mail: e-mail confirmado
        user.email_verified_at = now()
    return user


def delete_account(db: Session, user: User, password: str) -> None:
    """Exclusão definitiva (LGPD): remove respostas, pontuações, tokens e o cadastro.
    O ranking é recalculado sem o usuário. O log de auditoria guarda só o ID."""
    if not verify_password(user.password_hash, password):
        raise AppError("Senha incorreta.", 401, "credenciais")
    if user.role == "admin":
        raise AppError("A conta de administrador não pode ser excluída pelo site.", 400)
    email, name, uid = user.email, user.display_name, user.id
    db.execute(delete(Answer).where(Answer.user_id == uid))
    db.execute(delete(RoundScore).where(RoundScore.user_id == uid))
    db.execute(delete(SeasonScore).where(SeasonScore.user_id == uid))
    db.execute(delete(AuthToken).where(AuthToken.user_id == uid))
    audit(db, actor=None, action="user.deleted", entity="user", entity_id=uid,
          note="Conta excluída pelo próprio usuário (LGPD)")
    db.delete(user)
    db.flush()
    queue_email(db, template="account_deleted", to=email, context={"display_name": name})
    try:
        from app.services.scoring import recompute_season_ranking
        recompute_season_ranking(db)
    except ImportError:
        pass


def export_data(db: Session, user: User) -> dict:
    """Portabilidade (LGPD): todos os dados pessoais do usuário."""
    answers = db.scalars(select(Answer).where(Answer.user_id == user.id)).all()
    scores = db.scalars(select(RoundScore).where(RoundScore.user_id == user.id)).all()
    return {
        "cadastro": {"apelido": user.display_name, "email": user.email,
                     "criado_em": user.created_at.isoformat() if user.created_at else None,
                     "email_confirmado_em": user.email_verified_at.isoformat() if user.email_verified_at else None,
                     "termos_aceitos_em": user.terms_accepted_at.isoformat(),
                     "versao_politica_privacidade": user.privacy_version,
                     "recebe_emails_nao_essenciais": user.marketing_opt_in},
        "respostas": [{"pergunta_id": a.question_id, "resposta": a.value, "acertou": a.is_correct,
                       "pontos": a.points_awarded} for a in answers],
        "pontuacoes_por_rodada": [{"rodada_id": r.round_id, "pontos": r.points, "acertos": r.correct_count}
                                  for r in scores],
    }


def create_admin(db: Session, *, email: str, display_name: str, password: str) -> User:
    existing = db.scalar(select(User).where(User.role == "admin", User.deleted_at.is_(None)))
    if existing and existing.email.lower() != email.lower():
        raise AppError("Já existe um administrador. O sistema tem um único admin.")
    problem = password_problem(password, email)
    if problem:
        raise AppError(problem)
    user = existing or find_by_email(db, email)
    if user is None:
        user = User(display_name=validate_display_name(display_name), email=email.strip().lower(),
                    password_hash="", terms_accepted_at=now(),
                    privacy_version=get_settings().privacy_policy_version)
        db.add(user)
    if user.id is not None:
        user.session_version += 1  # senha trocada: derruba sessões antigas
    user.role = Role.admin
    user.password_hash = hash_password(password)
    user.email_verified_at = user.email_verified_at or now()
    db.flush()
    return user
