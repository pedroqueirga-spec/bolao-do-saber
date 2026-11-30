"""Celery: worker e agenda (beat). Horários em America/Sao_Paulo."""
from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

s = get_settings()
celery_app = Celery("bolao", broker=s.redis_url, backend=None, include=["app.tasks.jobs"])
celery_app.conf.update(
    timezone=s.timezone,
    enable_utc=True,
    task_default_queue="default",
    task_routes={"app.tasks.jobs.flush_emails": {"queue": "email"}},
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        # calendário da temporada (datas, horários, status, remarcações)
        "sync-calendar": {"task": "app.tasks.jobs.sync_calendar", "schedule": crontab(minute=7, hour="*/3")},
        # elencos dos 20 clubes (autocomplete de jogadores)
        "sync-squads": {"task": "app.tasks.jobs.sync_squads", "schedule": crontab(minute=23, hour=5)},
        # janela de jogo: só consulta o Flashscore se houver jogo em andamento
        "poll-live": {"task": "app.tasks.jobs.poll_live", "schedule": float(s.live_poll_seconds)},
        # reconferência 2h após o apito final
        "recheck-finished": {"task": "app.tasks.jobs.recheck_finished", "schedule": crontab(minute="*/10")},
        # ciclo de vida das rodadas: rascunho, lembretes, travas, fechamento
        "round-lifecycle": {"task": "app.tasks.jobs.round_lifecycle", "schedule": crontab(minute="*/5")},
        # fila de e-mails (também disparada logo após cada ação)
        "flush-emails": {"task": "app.tasks.jobs.flush_emails", "schedule": 30.0},
    },
)
