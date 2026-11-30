"""Fila de e-mails (padrão outbox).

`queue_email` grava uma linha em email_log na MESMA transação da ação que o
originou. O worker (`flush_queue`) renderiza e envia respeitando
EMAIL_RATE_PER_SECOND, com até 5 tentativas. Assim nenhum e-mail se perde se
a API ou o worker caírem, e nenhum e-mail sai de uma transação desfeita."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_unsubscribe_token
from app.core.timeutil import now
from app.db.models import EmailLog, User
from app.email.providers import OutgoingEmail, RateLimited, get_provider
from app.email.render import TEMPLATES, render

log = logging.getLogger("email")
MAX_ATTEMPTS = 5


def queue_email(db: Session, *, template: str, to: str, context: dict, user: User | None = None,
                dedupe_key: str | None = None) -> EmailLog | None:
    _, essential = TEMPLATES[template]
    if dedupe_key and db.scalar(select(EmailLog).where(EmailLog.dedupe_key == dedupe_key)):
        return None
    row = EmailLog(user_id=user.id if user else None, to_address=to, template=template,
                   subject=template, context=context, dedupe_key=dedupe_key, essential=essential,
                   status="queued")
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:  # corrida com outro worker: já enfileirado
        return None
    return row


def queue_admin(db: Session, *, template: str, context: dict, dedupe_key: str | None = None) -> None:
    admin = db.scalar(select(User).where(User.role == "admin", User.deleted_at.is_(None)))
    to = admin.email if admin else get_settings().admin_email
    queue_email(db, template=template, to=to, context=context, user=admin, dedupe_key=dedupe_key)


def _build(db: Session, row: EmailLog) -> OutgoingEmail | None:
    s = get_settings()
    ctx = dict(row.context or {})
    headers: dict[str, str] = {}
    user = db.get(User, row.user_id) if row.user_id else None
    if not row.essential:
        if user is None or user.deleted_at is not None or not user.marketing_opt_in:
            return None
        url = f"{s.api_base_url}/api/email/unsubscribe?token={create_unsubscribe_token(user.id)}"
        ctx["unsubscribe_url"] = url
        headers["List-Unsubscribe"] = f"<{url}>"
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    subject, html, text = render(row.template, ctx)
    row.subject = subject[:200]
    return OutgoingEmail(to=row.to_address, subject=subject, html=html, text=text, headers=headers)


def flush_queue(db: Session, limit: int = 500, sleep: Callable[[float], None] = time.sleep) -> dict:
    """Envia e-mails pendentes. Chamado pelo worker (e diretamente nos testes)."""
    s = get_settings()
    provider = get_provider()
    interval = 1.0 / s.email_rate_per_second if s.email_rate_per_second > 0 else 0
    stats = {"sent": 0, "skipped": 0, "failed": 0}
    rows = db.scalars(
        select(EmailLog).where(EmailLog.status == "queued").order_by(EmailLog.id)
        .limit(limit).with_for_update(skip_locked=True)
    ).all()
    for i, row in enumerate(rows):
        msg = _build(db, row)
        if msg is None:
            row.status = "skipped"
            stats["skipped"] += 1
            db.commit()
            continue
        if i and interval:
            sleep(interval)
        row.attempts += 1
        try:
            row.provider_id = provider.send(msg)
            row.status, row.sent_at, row.error = "sent", now(), None
            stats["sent"] += 1
        except RateLimited as exc:
            row.error = str(exc)
            log.warning("limite do provedor atingido; o restante fica na fila")
            db.commit()
            break
        except Exception as exc:  # noqa: BLE001 - qualquer falha do provedor
            row.error = str(exc)[:2000]
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                stats["failed"] += 1
            log.error("falha ao enviar e-mail %s (%s): %s", row.id, row.template, exc)
        db.commit()
    return stats
