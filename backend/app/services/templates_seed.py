from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import QuestionTemplate
from app.domain.templates import REGISTRY


def seed_templates(db: Session) -> None:
    s = get_settings()
    overrides = {"placar_exato": s.exact_score_points}
    for key, tpl in REGISTRY.items():
        row = db.get(QuestionTemplate, key)
        if row is None:
            row = QuestionTemplate(key=key, enabled=True, config={},
                                   default_points=overrides.get(key, tpl.default_points))
            db.add(row)
        row.name = tpl.name
        row.answer_type = tpl.answer_type
    db.flush()
