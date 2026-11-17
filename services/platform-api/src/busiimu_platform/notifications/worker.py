"""Bounded SMTP outbox delivery. No tokens, message bodies or SMTP errors are logged."""

import argparse
import json
import smtplib
import ssl
import time
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Literal
from uuid import uuid4

from cryptography.fernet import InvalidToken
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from busiimu_platform.notifications.service import cipher


class MailSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    app_env: Literal["local", "test", "staging", "production"] = "local"
    mail_database_url: SecretStr
    outbox_keys: SecretStr
    smtp_host: str = Field(min_length=1)
    smtp_port: int = Field(default=587, gt=0, le=65535)
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = "Busiimu <noreply@example.com>"
    smtp_security: Literal["starttls", "ssl", "plain"] = "starttls"

    @model_validator(mode="after")
    def secure_transport(self) -> "MailSettings":
        if self.smtp_security == "plain" and self.app_env not in {"local", "test"}:
            raise ValueError("SMTP TLS is required outside local/test")
        if not self.mail_database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("MAIL_DATABASE_URL must use PostgreSQL psycopg")
        cipher(self.outbox_keys.get_secret_value())
        return self


def send(settings: MailSettings, payload: dict[str, str]) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = payload["to"]
    message["Subject"] = payload["subject"]
    message.set_content(payload["body"])
    context = ssl.create_default_context()
    client = (
        smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10, context=context)
        if settings.smtp_security == "ssl"
        else smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
    )
    with client:
        if settings.smtp_security == "starttls":
            client.starttls(context=context)
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        client.send_message(message)


def deliver_one(settings: MailSettings, engine: Engine) -> bool:
    with engine.begin() as connection:
        connection.execute(
            text("""UPDATE notifications.delivery_outbox
          SET payload=NULL,state='expired',lease_id=NULL,lease_until=NULL
          WHERE expires_at<=now() AND payload IS NOT NULL
          AND (lease_until IS NULL OR lease_until<now())""")
        )
    lease = uuid4()
    with engine.begin() as connection:
        row = (
            connection.execute(
                text("""UPDATE notifications.delivery_outbox SET state='sending',
          attempts=attempts+1,lease_id=:lease,lease_until=now()+interval '120 seconds'
          WHERE id=(SELECT id FROM notifications.delivery_outbox
           WHERE (state='pending' AND available_at<=now()) OR (state='sending' AND
lease_until<now())
           ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *"""),
                {"lease": lease},
            )
            .mappings()
            .first()
        )
    if row is None:
        return False
    state, problem = "sent", None
    try:
        if row["expires_at"] <= datetime.now(UTC):
            state = "expired"
        elif row["attempts"] > 5:
            state, problem = "failed", "attempt_limit"
        else:
            function = (
                "tenancy.delivery_proof_valid"
                if row["proof_kind"] == "invitation"
                else "identity.delivery_proof_valid"
            )
            with engine.connect() as connection:
                valid = connection.execute(
                    text("SELECT " + function + "(:id)"), {"id": row["proof_id"]}
                ).scalar()
            if not valid:
                state = "expired"
            else:
                payload = json.loads(
                    cipher(settings.outbox_keys.get_secret_value()).decrypt(row["payload"].encode())
                )
                send(settings, payload)
    except InvalidToken:
        # Keep encrypted payload for key-restoration/rotation until bounded expiry.
        state, problem = (
            ("failed" if row["attempts"] >= 5 else "pending"),
            "encryption_key_unavailable",
        )
    except (OSError, smtplib.SMTPException, ValueError, KeyError):
        state, problem = ("failed" if row["attempts"] >= 5 else "pending"), "delivery_unavailable"
    with engine.begin() as connection:
        connection.execute(
            text("""UPDATE notifications.delivery_outbox SET state=:state,last_error=:error,
          available_at=now()+:delay * interval '1 second',lease_until=NULL,lease_id=NULL,
          payload=CASE WHEN :state IN ('sent','expired') THEN NULL ELSE payload END
          WHERE id=:id AND lease_id=:lease"""),
            {
                "state": state,
                "error": problem,
                "delay": min(1800, 30 * 2 ** min(row["attempts"], 5)),
                "id": row["id"],
                "lease": lease,
            },
        )
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    arguments = parser.parse_args()
    settings = MailSettings()
    engine = create_engine(
        settings.mail_database_url.get_secret_value(), pool_pre_ping=True, hide_parameters=True
    )
    try:
        while True:
            processed = deliver_one(settings, engine)
            if arguments.once and not processed:
                break
            if not processed:
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
