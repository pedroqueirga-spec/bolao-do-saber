"""Modo simulação ponta a ponta (offline, com a Rodada 37 real gravada)."""
import os

from app.core.timeutil import now
from app.email.providers import MemoryProvider
from app.services.simulation import SimOptions, run_simulation

SIM_URL = os.environ.get("SIM_TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/bolao_sim_test")


def test_simulation_round_37_with_postponed_match(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "email_provider", "memory")
    MemoryProvider.outbox.clear()
    rep = run_simulation(SimOptions(round_number=37, users=8, postpone="auto", offline=True,
                                    database_url=SIM_URL, inbox="teste@exemplo.com.br"), echo=lambda s: None)
    text = "\n".join(rep.lines)
    assert "Rascunho gerado (10 perguntas)" in text
    assert "rodada publicada" in text
    assert "Rodada fechada e corrigida" in text
    assert "Pendente (jogo adiado)" in text
    assert "pontos creditados na(s) rodada(s) [38]" in text
    assert "0 com falha" in text
    subjects = [m.subject for m in MemoryProvider.outbox]
    assert sum("Seu resultado na Rodada 37" in s for s in subjects) == 8
    assert any("Rascunho da Rodada 37" in s for s in subjects)
    assert any("Jogo adiado na Rodada 37" in s for s in subjects)
    assert all(m.to.startswith("teste") and m.to.endswith("@exemplo.com.br") for m in MemoryProvider.outbox)
    # o relógio simulado é desligado ao final
    assert now().year >= 2026 and abs((now() - now()).total_seconds()) < 1
