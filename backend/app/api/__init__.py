from __future__ import annotations

import importlib
import logging
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.errors import AppError

log = logging.getLogger(__name__)

# módulos de rotas (cada um expõe `router`)
ROUTERS = ["app.api.auth", "app.api.players", "app.api.public", "app.api.play", "app.api.admin"]

_SAFE = {"GET", "HEAD", "OPTIONS"}


def register_routes(app: FastAPI) -> None:
    s = get_settings()
    if s.app_env == "production" and not s.turnstile_secret_key:
        raise RuntimeError("TURNSTILE_SECRET_KEY é obrigatório em produção (CAPTCHA do cadastro).")
    if s.app_env == "production" and s.secret_key.startswith("dev-"):
        raise RuntimeError("Defina SECRET_KEY em produção.")

    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.message, "code": exc.code})

    allowed = {urlparse(s.public_base_url).netloc, urlparse(s.api_base_url).netloc}

    @app.middleware("http")
    async def _origin_check(request: Request, call_next):
        """Proteção CSRF: requisições que alteram estado precisam vir do nosso domínio."""
        if request.method not in _SAFE and request.url.path != "/api/email/unsubscribe":
            origin = request.headers.get("origin") or request.headers.get("referer")
            if origin and urlparse(origin).netloc not in allowed:
                return JSONResponse(status_code=403, content={"detail": "Origem não permitida."})
        return await call_next(request)

    for name in ROUTERS:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name == name:
                continue  # rota de etapa futura
            raise
        app.include_router(module.router)
