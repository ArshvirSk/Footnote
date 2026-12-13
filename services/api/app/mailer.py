"""Transactional email dispatch for auth verification, resets, and invitations."""

from __future__ import annotations

import asyncio
import smtplib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage

from services.api.app.config import settings
from services.api.app.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DispatchedEmail:
    """Captured email record for SMTP dispatch or local/test inspection."""

    to_email: str
    subject: str
    kind: str
    action_url: str
    text_body: str
    html_body: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# In-memory outbox populated only when SMTP is not configured (local dev & automated tests).
DEV_MAIL_OUTBOX: list[DispatchedEmail] = []
_MAX_OUTBOX = 200


def _send_smtp_sync(msg: EmailMessage) -> None:
    host = settings.smtp_host.strip()
    port = int(settings.smtp_port)
    if settings.smtp_use_tls and port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
        return

    with smtplib.SMTP(host, port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)


async def send_auth_email(
    *,
    to_email: str,
    subject: str,
    kind: str,
    action_url: str,
    text_body: str,
    html_body: str,
) -> bool:
    """Send an auth email via SMTP when configured, else store in DEV_MAIL_OUTBOX.

    Returns True if delivered via SMTP, False if routed to local outbox.
    Never logs raw tokens, action URLs, or full email addresses.
    """
    domain = to_email.split("@", 1)[1] if "@" in to_email else "unknown"
    if settings.smtp_host.strip():
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from_email
        msg["To"] = to_email
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
        await asyncio.to_thread(_send_smtp_sync, msg)
        logger.info("auth_email_sent_smtp", kind=kind, recipient_domain=domain)
        return True

    DEV_MAIL_OUTBOX.append(
        DispatchedEmail(
            to_email=to_email,
            subject=subject,
            kind=kind,
            action_url=action_url,
            text_body=text_body,
            html_body=html_body,
        )
    )
    if len(DEV_MAIL_OUTBOX) > _MAX_OUTBOX:
        del DEV_MAIL_OUTBOX[: len(DEV_MAIL_OUTBOX) - _MAX_OUTBOX]
    logger.info("auth_email_queued_dev_outbox", kind=kind, recipient_domain=domain)
    return False
