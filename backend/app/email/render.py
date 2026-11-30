"""Renderização dos e-mails (Jinja2, HTML + texto)."""
from __future__ import annotations

import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.core.config import get_settings

_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
)

# template -> (assunto, essencial?)
TEMPLATES: dict[str, tuple[str, bool]] = {
    "verify_email": ("Confirme seu e-mail no {app_name}", True),
    "reset_password": ("Redefinição de senha — {app_name}", True),
    "account_deleted": ("Sua conta foi excluída — {app_name}", True),
    "draft_ready": ("Rascunho da Rodada {round_number} pronto para revisão", True),
    "approval_reminder": ("Lembrete: Rodada {round_number} ainda não foi publicada", True),
    "round_published": ("As perguntas da Rodada {round_number} estão no ar", False),
    "review_summary": ("Conferência da Rodada {round_number}: confirme o envio dos resultados", True),
    "round_results": ("Seu resultado na Rodada {round_number}", False),
    "postponed_notice": ("Jogo adiado na Rodada {round_number}: {match_label}", True),
    "admin_alert": ("[Admin] {title}", True),
}


def _html_to_text(html: str) -> str:
    t = re.sub(r"<(br|/p|/tr|/h\d|/li)[^>]*>", "\n", html, flags=re.I)
    t = re.sub(r"<a [^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", r"\2 (\1)", t, flags=re.I | re.S)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def render(template: str, context: dict) -> tuple[str, str, str]:
    """Devolve (assunto, html, texto)."""
    s = get_settings()
    subject_fmt, _ = TEMPLATES[template]
    ctx = {"app_name": s.app_name, "public_base_url": s.public_base_url, **context}
    subject = subject_fmt.format(**ctx)
    html = _env.get_template(f"{template}.html").render(subject=subject, **ctx)
    import html as _h
    return subject, html, _h.unescape(_html_to_text(html))
