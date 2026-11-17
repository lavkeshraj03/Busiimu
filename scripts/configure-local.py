"""Create a local-only .env without printing generated credentials."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"
if target.exists():
    raise SystemExit(".env already exists; it was not changed.")
text = (root / ".env.example").read_text()
text = text.replace("replace_with_local_migration_password", secrets.token_hex(24))
text = text.replace("replace_with_local_runtime_password", secrets.token_hex(24))
with target.open("x") as stream:
    target.chmod(0o600)
    stream.write(text)
print("Created .env with distinct local database passwords. Keep it out of Git.")
