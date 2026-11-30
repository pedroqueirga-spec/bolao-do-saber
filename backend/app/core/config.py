"""Configuração central. Tudo vem de variáveis de ambiente (prefixo opcional
no .env); nenhum segredo fica no código."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- aplicação ---
    app_name: str = "Bolão do Saber — Quiz do Brasileirão"
    app_env: str = "development"  # development | test | production
    public_base_url: str = "http://localhost:3000"
    api_base_url: str = "http://localhost:8080"
    timezone: str = "America/Sao_Paulo"
    secret_key: str = Field(default="dev-insecure-change-me-0123456789abcdef", min_length=32)
    admin_email: str = "admin@example.com"

    # --- infraestrutura ---
    database_url: str = "postgresql+psycopg://postgres@localhost:5432/bolao"
    redis_url: str = "redis://localhost:6379/0"

    # --- Flashscore (scraper local) ---
    flashscore_base_url: str = "http://flashscore-scraper:8000"
    flashscore_tournament_link: str = "/football/brazil/serie-a/"
    flashscore_timeout_seconds: float = 20.0
    flashscore_max_retries: int = 4
    flashscore_backoff_base_seconds: float = 1.0

    # --- e-mail ---
    email_provider: str = "smtp"  # smtp | resend | ses | console
    email_from: str = "Bolão do Saber <nao-responda@example.com>"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    resend_api_key: str = ""
    ses_region: str = "sa-east-1"
    email_rate_per_second: float = 5.0

    # --- segurança ---
    turnstile_secret_key: str = ""  # vazio = CAPTCHA desligado (apenas dev/test)
    turnstile_site_key: str = ""
    session_ttl_hours: int = 24 * 14
    verify_token_ttl_hours: int = 48
    reset_token_ttl_minutes: int = 60
    login_rate_limit: str = "5/minute"
    signup_rate_limit: str = "3/minute"
    login_lockout_failures: int = 10
    login_lockout_minutes: int = 15
    privacy_policy_version: str = "2026-11"

    # --- regras do jogo ---
    questions_per_round: int = 10
    draft_days_before_first_match: int = 5
    approval_reminder_hours_before: int = 24
    stability_recheck_hours: float = 2.0
    results_auto_send_hours: int = 0  # 0 = nunca envia sem confirmação
    default_points: int = 10
    exact_score_points: int = 25
    hard_question_points: int = 15
    top_scorer_single_goal_rule: str = "any_scorer"  # any_scorer | void
    total_goals_bands: str = "0-15,16-20,21-25,26+"
    live_poll_seconds: int = 120
    history_rounds_no_repeat: int = 3
    round_outlier_days: float = 4.0  # jogo a mais de N dias da mediana da rodada = remarcado

    # --- modo simulação ---
    simulation_database_url: str = "postgresql+psycopg://postgres@localhost:5432/bolao_simulacao"
    simulation_inbox: str = "caixa-de-teste@exemplo.com.br"  # e-mails fictícios usam o "+": caixa+torcedor01@...


@lru_cache
def get_settings() -> Settings:
    return Settings()
