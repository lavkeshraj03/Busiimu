"""Create a local-only .env without printing generated credentials."""

import base64
import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"
if target.exists():
    raise SystemExit(".env already exists; it was not changed.")
text = (root / ".env.example").read_text()
text = text.replace("replace_with_local_migration_password", secrets.token_hex(24))
text = text.replace("replace_with_local_runtime_password", secrets.token_hex(24))
text = text.replace("replace_with_local_identity_password", secrets.token_hex(24))
text = text.replace("replace_with_local_mail_password", secrets.token_hex(24))
text = text.replace("replace_with_local_event_password", secrets.token_hex(24))
text = text.replace("replace_with_local_broker_password", secrets.token_hex(24))
text = text.replace("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", base64.urlsafe_b64encode(os.urandom(32)).decode())
text = text.replace("replace_with_random_32_byte_rate_key", secrets.token_hex(32))
with target.open("x") as stream:
    target.chmod(0o600)
    stream.write(text)
print("Created .env with distinct local database passwords. Keep it out of Git.")
