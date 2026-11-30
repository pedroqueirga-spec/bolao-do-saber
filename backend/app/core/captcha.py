"""Verificação do Cloudflare Turnstile no cadastro."""
import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verify_captcha(token: str | None, remote_ip: str | None = None) -> bool:
    s = get_settings()
    if not s.turnstile_secret_key:
        # Desligado: só é aceito fora de produção (ver checagem no startup).
        return True
    if not token:
        return False
    try:
        resp = httpx.post(VERIFY_URL, data={"secret": s.turnstile_secret_key, "response": token,
                                            "remoteip": remote_ip or ""}, timeout=10)
        return bool(resp.json().get("success"))
    except (httpx.HTTPError, ValueError) as exc:
        log.error("falha ao verificar CAPTCHA: %s", exc)
        return False
