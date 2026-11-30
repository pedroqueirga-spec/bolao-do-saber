"""Tempo: tudo é armazenado em UTC (timestamptz) e exibido em America/Sao_Paulo.
`now()` é o único relógio do sistema, para que os testes possam congelá-lo."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import get_settings

UTC = timezone.utc


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


_simulated: datetime | None = None


def now() -> datetime:
    """Relógio único do sistema. No modo simulação, devolve o horário simulado."""
    return _simulated if _simulated is not None else datetime.now(UTC)


def set_simulated_now(dt: datetime | None) -> None:
    """Só para o modo simulação (rodada passada rodando 'ao vivo')."""
    global _simulated
    _simulated = dt


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def local(dt: datetime) -> datetime:
    return dt.astimezone(tz())


def fmt_local(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    return local(dt).strftime("%d/%m/%Y %H:%M")
