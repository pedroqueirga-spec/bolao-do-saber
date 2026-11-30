from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, rate_limit
from app.core.captcha import verify_captcha
from app.core.config import get_settings
from app.core.errors import AppError, TooManyRequests
from app.core.ratelimit import hit
from app.core.security import SESSION_COOKIE, create_session_token, decode_unsubscribe_token
from app.db.models import User
from app.db.session import get_db
from app.services import users

router = APIRouter(prefix="/api", tags=["autenticação"])
s = get_settings()


class RegisterIn(BaseModel):
    display_name: str = Field(min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    accept_terms: bool
    captcha_token: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=128)


def user_out(u: User) -> dict:
    return {"id": u.id, "display_name": u.display_name, "email": u.email, "role": u.role.value,
            "email_verified": u.email_verified_at is not None, "marketing_opt_in": u.marketing_opt_in,
            "created_at": u.created_at.isoformat() if u.created_at else None}


def _set_session(response: Response, user: User) -> None:
    response.set_cookie(SESSION_COOKIE, create_session_token(user.id, user.session_version),
                        max_age=s.session_ttl_hours * 3600, httponly=True,
                        secure=s.app_env == "production", samesite="lax", path="/")


REGISTER_OK = ("Cadastro recebido! Enviamos um link de confirmação para o seu e-mail. "
               "Confirme para começar a jogar.")


@router.post("/auth/register", status_code=201,
             dependencies=[Depends(rate_limit("signup", s.signup_rate_limit))])
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if not verify_captcha(body.captcha_token, client_ip(request)):
        raise AppError("Não conseguimos confirmar que você não é um robô. Tente de novo.", 400, "captcha")
    users.register(db, display_name=body.display_name, email=body.email, password=body.password,
                   accept_terms=body.accept_terms)
    db.commit()
    return {"message": REGISTER_OK}


@router.post("/auth/verify-email")
def verify_email(body: TokenIn, response: Response, db: Session = Depends(get_db)):
    user = users.verify_email(db, body.token)
    db.commit()
    _set_session(response, user)
    return {"message": "E-mail confirmado! Você já pode jogar.", "user": user_out(user)}


@router.post("/auth/resend-verification",
             dependencies=[Depends(rate_limit("resend", "3/hour"))])
def resend_verification(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.email_verified_at is None:
        users.send_verification(db, user)
        db.commit()
    return {"message": "Se necessário, enviamos um novo link de confirmação."}


@router.post("/auth/login", dependencies=[Depends(rate_limit("login", s.login_rate_limit))])
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    if not hit(f"login:email:{body.email.lower()}", "20/hour"):
        raise TooManyRequests()
    try:
        user = users.authenticate(db, body.email, body.password)
    finally:
        db.commit()  # persiste o contador de falhas mesmo quando a senha está errada
    _set_session(response, user)
    return {"user": user_out(user)}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"message": "Você saiu da sua conta."}


@router.post("/auth/forgot-password", dependencies=[Depends(rate_limit("forgot", "5/hour"))])
def forgot_password(body: EmailIn, db: Session = Depends(get_db)):
    users.request_password_reset(db, body.email)
    db.commit()
    return {"message": "Se houver uma conta com esse e-mail, enviaremos um link para redefinir a senha."}


@router.post("/auth/reset-password", dependencies=[Depends(rate_limit("reset", "10/hour"))])
def reset_password(body: ResetIn, response: Response, db: Session = Depends(get_db)):
    user = users.reset_password(db, body.token, body.password)
    db.commit()
    _set_session(response, user)
    return {"message": "Senha alterada com sucesso."}


# --------------------------------------------------------------- minha conta


class PrefsIn(BaseModel):
    marketing_opt_in: bool


class DeleteIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: str


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"user": user_out(user)}


@router.patch("/me/preferences")
def update_prefs(body: PrefsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.marketing_opt_in = body.marketing_opt_in
    db.commit()
    return {"user": user_out(user)}


@router.get("/me/export")
def export(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return users.export_data(db, user)


@router.delete("/me")
def delete_me(body: DeleteIn, response: Response, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    if body.confirm.strip().upper() != "EXCLUIR":
        raise AppError('Digite EXCLUIR para confirmar a exclusão da conta.')
    users.delete_account(db, user, body.password)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"message": "Sua conta e seus dados foram excluídos."}


# --------------------------------------------------------------- descadastro


def _unsubscribe(token: str, db: Session) -> bool:
    uid = decode_unsubscribe_token(token)
    user = db.get(User, uid) if uid else None
    if user is None:
        return False
    user.marketing_opt_in = False
    db.commit()
    return True


@router.get("/email/unsubscribe", response_class=HTMLResponse)
def unsubscribe_page(token: str, db: Session = Depends(get_db)):
    ok = _unsubscribe(token, db)
    msg = ("Pronto! Você não receberá mais e-mails de novas rodadas e resultados. "
           "E-mails essenciais (senha, conta) continuam sendo enviados. "
           "Você pode reativar em Minha conta.") if ok else "Link de descadastro inválido."
    return HTMLResponse(f'<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
                        f'<title>Descadastro</title><body style="font-family:sans-serif;padding:2rem">'
                        f"<p>{msg}</p></body></html>", status_code=200 if ok else 400)


@router.post("/email/unsubscribe")
def unsubscribe_one_click(token: str, db: Session = Depends(get_db)):
    """RFC 8058 (List-Unsubscribe-Post)."""
    if not _unsubscribe(token, db):
        raise AppError("Link de descadastro inválido.")
    return {"message": "Descadastrado."}
