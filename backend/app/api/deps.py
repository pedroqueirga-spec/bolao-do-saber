from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError, Forbidden, TooManyRequests
from app.core.ratelimit import hit
from app.core.security import SESSION_COOKIE, decode_session_token
from app.db.models import Role, User
from app.db.session import get_db


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    decoded = decode_session_token(token)
    if not decoded:
        return None
    user = db.get(User, decoded[0])
    if user is None or user.deleted_at is not None or user.session_version != decoded[1]:
        return None
    return user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise AppError("Faça login para continuar.", 401, "nao_autenticado")
    return user


def verified_user(user: User = Depends(current_user)) -> User:
    if user.email_verified_at is None:
        raise AppError("Confirme seu e-mail antes de jogar. Verifique sua caixa de entrada.", 403,
                       "email_nao_confirmado")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != Role.admin:
        raise Forbidden()
    return user


def rate_limit(name: str, rate: str):
    def dep(request: Request) -> None:
        if not hit(f"{name}:ip:{client_ip(request)}", rate):
            raise TooManyRequests()
    return dep
