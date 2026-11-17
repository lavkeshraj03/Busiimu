import json
from datetime import datetime
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, MultiFernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


def cipher(keys: str) -> MultiFernet:
    return MultiFernet([Fernet(key.encode()) for key in keys.split(",")])


async def enqueue(
    connection: AsyncConnection,
    keys: str,
    recipient: str,
    subject: str,
    link: str,
    kind: str,
    proof_id: UUID,
    expires: datetime,
    tenant_id: UUID | None = None,
) -> None:
    payload = (
        cipher(keys)
        .encrypt(
            json.dumps(
                {
                    "to": recipient,
                    "subject": subject,
                    "body": (
                        f"{subject}\n\nOpen this link to continue:\n{link}\n\n"
                        "If you did not request this, ignore it."
                    ),
                }
            ).encode()
        )
        .decode()
    )
    await connection.execute(
        text("""INSERT INTO notifications.delivery_outbox
        (id,tenant_id,proof_kind,proof_id,payload,expires_at)
        VALUES (:id,:tenant,:kind,:proof,:payload,:expires)"""),
        {
            "id": uuid4(),
            "tenant": tenant_id,
            "kind": kind,
            "proof": proof_id,
            "payload": payload,
            "expires": expires,
        },
    )
