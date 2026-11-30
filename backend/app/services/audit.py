from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import AuditLog, User


def audit(db: Session, *, actor: User | None, action: str, entity: str, entity_id=None,
          before: dict | None = None, after: dict | None = None, note: str | None = None) -> AuditLog:
    row = AuditLog(actor_id=actor.id if actor else None, action=action, entity=entity,
                   entity_id=str(entity_id) if entity_id is not None else None,
                   before=before, after=after, note=note)
    db.add(row)
    db.flush()
    return row


def diff(before: dict, after: dict) -> tuple[dict, dict]:
    """Só os campos que mudaram."""
    keys = [k for k in after if before.get(k) != after.get(k)]
    return {k: before.get(k) for k in keys}, {k: after[k] for k in keys}
