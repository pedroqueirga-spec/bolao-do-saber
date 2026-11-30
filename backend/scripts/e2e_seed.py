"""Prepara um banco para os testes E2E (offline, com as fixtures reais gravadas).

    DATABASE_URL=... python scripts/e2e_seed.py
Cria: temporada 2026 real, elencos, modelos, rascunho da Rodada 38,
admin (admin@exemplo.com.br / AdminForte#2026) e jogador (jogador@exemplo.com.br / Jogador#2026).
"""
import httpx
from sqlalchemy import select, text

from app.db.models import Round, User
from app.db.session import get_engine, session_scope
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.replay import ReplayTransport
from app.services import catalog, generation, sync, users
from app.services.templates_seed import seed_templates

with get_engine().begin() as conn:
    conn.execute(text("TRUNCATE users, seasons, teams, players, api_cache, audit_log, email_log, "
                      "question_templates RESTART IDENTITY CASCADE"))

with session_scope() as db:
    fs = FlashscoreClient(db, http=httpx.Client(base_url="http://replay", transport=ReplayTransport()))
    catalog.seed_teams(db)
    seed_templates(db)
    catalog.import_squads(db, fs)
    sync.sync_calendar(db, fs)
    for m in sync.matches_needing_events(db):
        try:
            sync.sync_match_events(db, fs, m)
        except Exception:
            pass  # só parte das súmulas está gravada
    users.create_admin(db, email="admin@exemplo.com.br", display_name="Admin", password="AdminForte#2026")
    u = User(display_name="Jogador E2E", email="jogador@exemplo.com.br", password_hash=users.hash_password("Jogador#2026"),
             terms_accepted_at=users.now(), privacy_version="x", email_verified_at=users.now())
    db.add(u)
    rnd = db.scalar(select(Round).where(Round.number == 38))
    generation.generate_draft(db, rnd, seed=38)
    print("E2E pronto: rodada", rnd.number, rnd.status.value)
