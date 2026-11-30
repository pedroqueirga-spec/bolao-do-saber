"""Aplicação FastAPI."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.app_name, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(
        CORSMiddleware, allow_origins=[s.public_base_url], allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError):
        erros = [{"campo": ".".join(str(p) for p in e["loc"][1:]), "mensagem": _pt(e)} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": "Dados inválidos.", "erros": erros})

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    try:
        from app.api import register_routes
        register_routes(app)
    except ImportError:  # rotas entram nas próximas etapas
        pass
    return app


_PT = {
    "missing": "Campo obrigatório.",
    "string_too_short": "Texto muito curto.",
    "string_too_long": "Texto muito longo.",
    "value_error": "Valor inválido.",
    "int_parsing": "Informe um número inteiro.",
    "greater_than_equal": "Valor abaixo do mínimo.",
    "less_than_equal": "Valor acima do máximo.",
}


def _pt(err: dict) -> str:
    t = err.get("type", "")
    if t == "value_error" and "email" in str(err.get("msg", "")).lower():
        return "E-mail inválido."
    if t == "value_error":
        msg = str(err.get("msg", ""))
        return msg.removeprefix("Value error, ") or _PT["value_error"]
    return _PT.get(t, "Valor inválido.")


app = create_app()
