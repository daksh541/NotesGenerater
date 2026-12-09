"""LECTRA Transactional Email Service Abstraction.

Supports:
- Resend HTTP API (when RESEND_API_KEY is configured)
- Standard SMTP (when SMTP_HOST is configured)
- Safe development/sandbox outbox (in-memory log, never sends uninvited external emails)
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List
from uuid import uuid4

import httpx

from ...domain.lectra import utc_now

logger = logging.getLogger(__name__)


class EmailNotificationService:
    def __init__(self) -> None:
        self.from_email = os.getenv("LECTRA_FROM_EMAIL", "no-reply@lectra.edu")
        self.frontend_url = os.getenv("LECTRA_FRONTEND_URL", "http://localhost:5173").rstrip("/")
        self.resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
        self.smtp_host = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_user = os.getenv("SMTP_USER", "").strip()
        self.smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
        self.dev_outbox: List[Dict[str, Any]] = []

    @property
    def is_live_provider_configured(self) -> bool:
        return bool(self.resend_api_key or self.smtp_host)

    def send_email(self, to_email: str, subject: str, text_body: str, html_body: str | None = None) -> Dict[str, Any]:
        record = {
            "id": f"eml_{uuid4().hex[:10]}",
            "to": to_email,
            "subject": subject,
            "text_body": text_body,
            "provider": "sandbox_outbox",
            "delivered": True,
            "created_at": utc_now(),
        }

        if self.resend_api_key:
            try:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(
                        "https://api.resend.com/emails",
                        headers={"Authorization": f"Bearer {self.resend_api_key}", "Content-Type": "application/json"},
                        json={
                            "from": self.from_email,
                            "to": [to_email],
                            "subject": subject,
                            "text": text_body,
                            "html": html_body or f"<p>{text_body}</p>",
                        },
                    )
                    record["provider"] = "resend"
                    record["delivered"] = resp.status_code in (200, 201)
                    if not record["delivered"]:
                        logger.warning("Resend email delivery returned HTTP %s", resp.status_code)
            except Exception as exc:
                logger.warning("Resend email delivery failed: %s", type(exc).__name__)
                record["delivered"] = False
        elif self.smtp_host:
            try:
                msg = EmailMessage()
                msg["Subject"] = subject
                msg["From"] = self.from_email
                msg["To"] = to_email
                msg.set_content(text_body)
                if html_body:
                    msg.add_alternative(html_body, subtype="html")
                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=10) as server:
                    server.starttls()
                    if self.smtp_user and self.smtp_password:
                        server.login(self.smtp_user, self.smtp_password)
                    server.send_message(msg)
                record["provider"] = "smtp"
                record["delivered"] = True
            except Exception as exc:
                logger.warning("SMTP email delivery failed: %s", type(exc).__name__)
                record["delivered"] = False

        self.dev_outbox.append(record)
        if len(self.dev_outbox) > 100:
            self.dev_outbox = self.dev_outbox[-100:]
        return record

    def send_verification_email(self, to_email: str, full_name: str, token: str) -> Dict[str, Any]:
        verify_url = f"{self.frontend_url}/verify-email?token={token}"
        body = (
            f"Hi {full_name},\n\n"
            f"Welcome to LECTRA! Verify your university email address using this link:\n{verify_url}\n\n"
            f"Or enter verification code: {token}\n"
        )
        return self.send_email(to_email, "Verify your LECTRA account", body)

    def send_password_reset_email(self, to_email: str, full_name: str, token: str) -> Dict[str, Any]:
        reset_url = f"{self.frontend_url}/reset-password?token={token}"
        body = (
            f"Hi {full_name},\n\n"
            f"We received a password reset request for your LECTRA account.\n"
            f"Reset link (expires in 30 minutes): {reset_url}\n\n"
            f"If you did not request this, you can safely ignore this email."
        )
        return self.send_email(to_email, "Reset your LECTRA password", body)

    def send_activity_notification(self, to_email: str, title: str, message: str) -> Dict[str, Any]:
        return self.send_email(to_email, f"LECTRA: {title}", message)


email_service = EmailNotificationService()
