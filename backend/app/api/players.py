from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import rate_limit
from app.db.session import get_db
from app.services import players

router = APIRouter(prefix="/api/players", tags=["jogadores"])


@router.get("/autocomplete", dependencies=[Depends(rate_limit("autocomplete", "120/minute"))])
def autocomplete(q: str = Query(min_length=1, max_length=60), db: Session = Depends(get_db)):
    return {"results": [players.candidate_out(c) for c in players.autocomplete(db, q)]}


class ResolveIn(BaseModel):
    text: str = Field(min_length=1, max_length=80)


MESSAGES = {
    "ok": "Jogador encontrado.",
    "suggestions": "Você quis dizer…?",
    "not_found": "Não encontramos nenhum jogador com esse nome. Confira a grafia e digite de novo.",
    "too_short": "Digite pelo menos 2 letras do nome do jogador.",
}


@router.post("/resolve", dependencies=[Depends(rate_limit("resolve", "60/minute"))])
def resolve(body: ResolveIn, db: Session = Depends(get_db)):
    r = players.resolve(db, body.text)
    return {
        "status": r.status,
        "message": MESSAGES[r.status],
        "player": players.candidate_out(r.player) if r.player else None,
        "suggestions": [players.candidate_out(c) for c in r.suggestions],
    }
