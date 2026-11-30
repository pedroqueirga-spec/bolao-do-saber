"""Rate limiting com janela fixa no Redis (compartilhado entre réplicas da API)."""
from __future__ import annotations

import logging
import time

import redis

from app.core.config import get_settings

log = logging.getLogger(__name__)

_WINDOWS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
_client: redis.Redis | None = None


def parse_rate(rate: str) -> tuple[int, int]:
    """'5/minute' -> (5, 60)."""
    n, _, unit = rate.partition("/")
    return int(n), _WINDOWS[unit.strip().rstrip("s")]


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)
    return _client


def hit(key: str, rate: str) -> bool:
    """Registra uma tentativa. Devolve False se o limite foi excedido.
    Se o Redis estiver fora, não bloqueia (fail-open) mas registra o erro;
    o bloqueio por conta (failed_logins) continua valendo no banco."""
    limit, window = parse_rate(rate)
    bucket = int(time.time() // window)
    k = f"rl:{key}:{bucket}"
    try:
        r = get_redis()
        count = r.incr(k)
        if count == 1:
            r.expire(k, window + 1)
        return count <= limit
    except redis.RedisError as exc:
        log.error("rate limit indisponível (%s): %s", key, exc)
        return True


def reset(prefix: str = "rl:") -> None:
    r = get_redis()
    for k in r.scan_iter(f"{prefix}*"):
        r.delete(k)
