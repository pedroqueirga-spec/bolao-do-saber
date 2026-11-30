"""Comandos de operação.

    python -m app.cli.manage seed            # clubes + temporada + modelos de pergunta
    python -m app.cli.manage import-teams    # confere clubes contra a classificação
    python -m app.cli.manage import-squads   # importa/atualiza os elencos dos 20 clubes
    python -m app.cli.manage sync --backfill  # calendário + eventos de todos os jogos encerrados
    python -m app.cli.manage create-admin --email voce@exemplo.com --name Admin
"""
from __future__ import annotations

import argparse
import getpass
import logging
import sys

from app.db.session import session_scope
from app.integrations.flashscore.client import FlashscoreClient
from app.services import catalog

log = logging.getLogger("manage")


def cmd_seed(_args) -> None:
    with session_scope() as db:
        n = catalog.seed_teams(db)
        catalog.ensure_season(db, year=2026)
        try:
            from app.services.templates_seed import seed_templates
            seed_templates(db)
        except ImportError:
            pass
        print(f"Seed concluído: {n} clube(s) novo(s).")


def cmd_import_teams(_args) -> None:
    with session_scope() as db:
        fs = FlashscoreClient(db)
        catalog.seed_teams(db)
        warnings = catalog.check_teams_against_standings(db, fs)
        for w in warnings:
            print("AVISO:", w)
        print("Clubes conferidos." if not warnings else f"{len(warnings)} aviso(s).")


def cmd_import_squads(args) -> None:
    with session_scope() as db:
        fs = FlashscoreClient(db)
        result = catalog.import_squads(db, fs, force=args.force)
        for team, (created, deactivated) in result.items():
            print(f"{team}: {created} novo(s), {deactivated} desativado(s)")


def cmd_sync(args) -> None:
    from app.services.sync import matches_needing_events, sync_calendar, sync_match_events
    with session_scope() as db:
        fs = FlashscoreClient(db)
        print("Calendário:", sync_calendar(db, fs, force=True))
        db.commit()
        if args.backfill:
            pending = matches_needing_events(db)
            print(f"Baixando eventos de {len(pending)} jogo(s)...")
            for i, m in enumerate(pending, 1):
                try:
                    sync_match_events(db, fs, m)
                    db.commit()
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    print(f"  falhou {m.flashscore_id}: {exc}")
                if i % 25 == 0:
                    print(f"  {i}/{len(pending)}")


def cmd_create_admin(args) -> None:
    from app.services.users import create_admin
    password = args.password or getpass.getpass("Senha do admin: ")
    with session_scope() as db:
        user = create_admin(db, email=args.email, display_name=args.name, password=password)
        print(f"Admin criado: {user.email}")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="manage")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed").set_defaults(func=cmd_seed)
    sub.add_parser("import-teams").set_defaults(func=cmd_import_teams)
    sq = sub.add_parser("import-squads")
    sq.add_argument("--force", action="store_true", help="ignora o cache")
    sq.set_defaults(func=cmd_import_squads)
    sy = sub.add_parser("sync", help="sincroniza calendário (e, com --backfill, eventos de todos os jogos)")
    sy.add_argument("--backfill", action="store_true")
    sy.set_defaults(func=cmd_sync)
    ca = sub.add_parser("create-admin")
    ca.add_argument("--email", required=True)
    ca.add_argument("--name", default="Admin")
    ca.add_argument("--password")
    ca.set_defaults(func=cmd_create_admin)
    args = p.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
