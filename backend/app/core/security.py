"""Senhas (argon2id), tokens de uso único, sessão (JWT em cookie httpOnly)."""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings
from app.core.timeutil import now

_ph = PasswordHasher()  # argon2id com parâmetros padrão recomendados (RFC 9106)

SESSION_COOKIE = "bolao_session"

_COMMON_PASSWORDS = {
    "12345678", "123456789", "1234567890", "password", "password1", "senha123", "senha1234",
    "qwerty123", "11111111", "00000000", "abcd1234", "flamengo", "palmeiras", "corinthians",
    "brasil123", "iloveyou", "admin123", "mudar123", "12341234", "87654321",
}


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _ph.check_needs_rehash(password_hash)


def password_problem(password: str, email: str | None = None) -> str | None:
    """Política mínima. Devolve a mensagem de erro em pt-BR ou None."""
    if len(password) < 8:
        return "A senha deve ter pelo menos 8 caracteres."
    if len(password) > 128:
        return "A senha deve ter no máximo 128 caracteres."
    if len(set(password)) < 3:
        return "A senha é muito simples."
    if password.lower() in _COMMON_PASSWORDS:
        return "Essa senha é muito comum. Escolha outra."
    if email and password.lower() == email.lower():
        return "A senha não pode ser igual ao e-mail."
    return None


def new_token() -> tuple[str, str]:
    """(token enviado ao usuário, hash armazenado)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_session_token(user_id: int, session_version: int) -> str:
    s = get_settings()
    payload = {"sub": str(user_id), "ver": session_version, "typ": "session",
               "exp": now() + timedelta(hours=s.session_ttl_hours), "iat": now()}
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_session_token(token: str) -> tuple[int, int] | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if data.get("typ") != "session":
        return None
    return int(data["sub"]), int(data.get("ver", 0))


def create_unsubscribe_token(user_id: int) -> str:
    """Link de descadastro sem login (não expira; só desliga e-mails não essenciais)."""
    return jwt.encode({"sub": str(user_id), "typ": "unsub"}, get_settings().secret_key, algorithm="HS256")


def decode_unsubscribe_token(token: str) -> int | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return int(data["sub"]) if data.get("typ") == "unsub" else None
