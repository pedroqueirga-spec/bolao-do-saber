"""Provedores de e-mail. Escolhido por EMAIL_PROVIDER.

- smtp:    qualquer SMTP (Mailpit em dev; Amazon SES via interface SMTP em produção)
- resend:  API HTTP do Resend
- console: imprime no log (dev sem Mailpit)
- memory:  guarda em memória (testes)
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import make_msgid

import httpx

from app.core.config import get_settings

log = logging.getLogger("email")


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    html: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)


class EmailProvider:
    def send(self, msg: OutgoingEmail) -> str:  # devolve id do provedor
        raise NotImplementedError


class SmtpProvider(EmailProvider):
    def send(self, msg: OutgoingEmail) -> str:
        s = get_settings()
        m = EmailMessage()
        m["From"] = s.email_from
        m["To"] = msg.to
        m["Subject"] = msg.subject
        m["Message-ID"] = make_msgid(domain=s.email_from.split("@")[-1].rstrip(">") or None)
        for k, v in msg.headers.items():
            m[k] = v
        m.set_content(msg.text)
        m.add_alternative(msg.html, subtype="html")
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
            if s.smtp_tls:
                smtp.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(m)
        return m["Message-ID"]


class ResendProvider(EmailProvider):
    def send(self, msg: OutgoingEmail) -> str:
        s = get_settings()
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {s.resend_api_key}"},
            json={"from": s.email_from, "to": [msg.to], "subject": msg.subject,
                  "html": msg.html, "text": msg.text, "headers": msg.headers},
            timeout=30,
        )
        if resp.status_code == 429:
            raise RateLimited("Resend: limite de envio atingido")
        resp.raise_for_status()
        return resp.json().get("id", "")


class ConsoleProvider(EmailProvider):
    def send(self, msg: OutgoingEmail) -> str:
        log.info("E-MAIL para %s | %s\n%s", msg.to, msg.subject, msg.text)
        return f"console-{uuid.uuid4()}"


class MemoryProvider(EmailProvider):
    outbox: list[OutgoingEmail] = []

    def send(self, msg: OutgoingEmail) -> str:
        MemoryProvider.outbox.append(msg)
        return f"mem-{len(MemoryProvider.outbox)}"


class RateLimited(Exception):
    pass


def get_provider() -> EmailProvider:
    name = get_settings().email_provider
    return {
        "smtp": SmtpProvider, "ses": SmtpProvider, "resend": ResendProvider,
        "console": ConsoleProvider, "memory": MemoryProvider,
    }[name]()
