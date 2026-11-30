"""Jobs agendados. Cada job abre sua própria sessão e é idempotente
(pode rodar de novo sem efeito colateral duplicado)."""
from __future__ import annotations

import logging

from app.db.session import session_scope
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.errors import FlashscoreError
from app.tasks.celery_app import celery_app

log = logging.getLogger("jobs")


@celery_app.task(autoretry_for=(FlashscoreError,), retry_backoff=60, max_retries=5)
def sync_calendar(force: bool = False) -> dict:
    from app.services.sync import matches_needing_events, sync_calendar as _sync, sync_match_events
    with session_scope() as db:
        fs = FlashscoreClient(db)
        result = _sync(db, fs, force=force)
        for m in matches_needing_events(db)[:100]:
            sync_match_events(db, fs, m)
        log.info("calendário sincronizado: %s", result)
        return result


@celery_app.task
def sync_squads() -> dict:
    from app.services.catalog import import_squads
    with session_scope() as db:
        result = import_squads(db, FlashscoreClient(db), force=True)
        return {k: list(v) for k, v in result.items()}


@celery_app.task
def poll_live() -> dict:
    from app.services.sync import poll_live as _poll
    with session_scope() as db:
        return _poll(db, FlashscoreClient(db))


@celery_app.task
def recheck_finished() -> dict:
    from app.services.sync import recheck_finished as _recheck
    with session_scope() as db:
        return _recheck(db, FlashscoreClient(db))


@celery_app.task
def round_lifecycle() -> dict:
    from app.services.lifecycle import run_lifecycle
    with session_scope() as db:
        return run_lifecycle(db)


@celery_app.task
def flush_emails() -> dict:
    from app.db.session import SessionLocal
    from app.services.emails import flush_queue
    db = SessionLocal()
    try:
        return flush_queue(db)
    finally:
        db.close()


def kick_email_queue() -> None:
    """Dispara o envio imediatamente (best-effort; o beat garante o envio de todo jeito)."""
    from app.core.config import get_settings
    if get_settings().app_env == "test":
        return
    try:
        flush_emails.delay()
    except Exception as exc:  # noqa: BLE001 - broker fora do ar não pode quebrar a requisição
        log.warning("não foi possível acionar a fila de e-mails agora: %s", exc)
