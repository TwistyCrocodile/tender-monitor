from __future__ import annotations

import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path


REQUIRED_EMAIL_VARS = (
    "EMAIL_HOST",
    "EMAIL_PORT",
    "EMAIL_USER",
    "EMAIL_PASSWORD",
    "EMAIL_TO",
    "EMAIL_FROM",
)


@dataclass(frozen=True)
class EmailSettings:
    host: str
    port: int
    user: str
    password: str
    to_address: str
    from_address: str

    @property
    def to_addresses(self) -> tuple[str, ...]:
        """Return all recipients configured in EMAIL_TO."""
        return parse_email_recipients(self.to_address)

    @property
    def recipients_display(self) -> str:
        return ", ".join(self.to_addresses)


def missing_email_vars() -> list[str]:
    return [name for name in REQUIRED_EMAIL_VARS if not os.getenv(name, "").strip()]


def load_email_settings() -> EmailSettings:
    missing = missing_email_vars()
    if missing:
        raise ValueError(f"Missing email environment variables: {', '.join(missing)}")

    port_value = os.environ["EMAIL_PORT"].strip()
    try:
        port = int(port_value)
    except ValueError as exc:
        raise ValueError("EMAIL_PORT must be an integer.") from exc

    to_address = os.environ["EMAIL_TO"].strip()
    if not parse_email_recipients(to_address):
        raise ValueError("EMAIL_TO must contain at least one email address.")

    return EmailSettings(
        host=os.environ["EMAIL_HOST"].strip(),
        port=port,
        user=os.environ["EMAIL_USER"].strip(),
        password=os.environ["EMAIL_PASSWORD"].strip(),
        to_address=to_address,
        from_address=os.environ["EMAIL_FROM"].strip(),
    )


def send_email(
    settings: EmailSettings,
    subject: str,
    body: str,
    attachment_path: Path | None = None,
) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.from_address
    message["To"] = ", ".join(settings.to_addresses)
    message.set_content(body)

    if attachment_path is not None:
        data = attachment_path.read_bytes()
        message.add_attachment(
            data,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=attachment_path.name,
        )

    with smtplib.SMTP(settings.host, settings.port, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(settings.user, settings.password)
        smtp.send_message(message)


def send_report_email(settings: EmailSettings, report_path: Path, subject: str, body: str) -> None:
    send_email(settings, subject, body, attachment_path=report_path)


def parse_email_recipients(value: str) -> tuple[str, ...]:
    """Parse the comma-separated EMAIL_TO value, preserving recipient order."""
    return tuple(address.strip() for address in value.split(",") if address.strip())
