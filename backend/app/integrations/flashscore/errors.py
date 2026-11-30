class FlashscoreError(Exception):
    """Falha ao falar com o scraper (rede, timeout, HTTP 5xx, erro reportado)."""


class FlashscoreFormatError(FlashscoreError):
    """A resposta do scraper não tem o formato esperado pelo adapter.

    Só o adapter levanta este erro: se o formato mudar, o adapter quebra de
    forma explícita e o restante do sistema continua com os dados já gravados."""
