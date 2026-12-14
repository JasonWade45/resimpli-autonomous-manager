"""Authenticated encryption for secrets at rest.

AES-256-GCM ciphertext is stored in SQLite. The 256-bit key lives in a separate
file outside the database, with owner-only permissions. Plaintext secrets are
never persisted and are never returned by API responses.
"""
from __future__ import annotations

import base64
import hashlib
import os
import stat
import threading
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.logging_config import get_logger

logger = get_logger("security.vault")


class VaultError(Exception):
    """Never include secret values in the message."""


class SecretVault:
    KEY_FILENAME = "secrets.key"

    def __init__(self, key_path: Path) -> None:
        self.key_path = Path(key_path)
        self._lock = threading.Lock()
        self._key = self._load_or_create_key()

    @classmethod
    def for_root(cls, root_dir: Path) -> "SecretVault":
        return cls(Path(root_dir) / "data" / cls.KEY_FILENAME)

    def _load_or_create_key(self) -> bytes:
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists():
            key = self.key_path.read_bytes()
            if len(key) != 32:
                raise VaultError("Encryption key file has an invalid length")
            return key
        key = AESGCM.generate_key(bit_length=256)
        self.key_path.write_bytes(key)
        try:
            os.chmod(self.key_path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:  # Windows: best-effort ACL hardening documented in guide
            logger.warning("Could not restrict key file permissions; secure it manually")
        logger.info("Created new secret encryption key (separate from database)")
        return key

    def encrypt(self, value: str | None) -> str:
        if not value:
            return ""
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._key).encrypt(nonce, str(value).encode("utf-8"), None)
        return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def decrypt(self, blob: str) -> str:
        if not blob:
            return ""
        try:
            raw = base64.urlsafe_b64decode(blob.encode("ascii"))
            nonce, ciphertext = raw[:12], raw[12:]
            return AESGCM(self._key).decrypt(nonce, ciphertext, None).decode("utf-8")
        except (ValueError, InvalidTag, UnicodeDecodeError) as exc:
            raise VaultError(f"Unable to decrypt stored secret ({type(exc).__name__})") from None

    @staticmethod
    def mask(value: str | None) -> str:
        """Display form: prefix plus fixed stars, e.g. sk-********************."""
        if not value:
            return ""
        prefix = value[:3] if len(value) >= 3 else value[:1]
        return f"{prefix}********************"

    @staticmethod
    def fingerprint(value: str | None) -> str:
        if not value:
            return ""
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:12]

    def rotate_key(self, new_key_path: Path) -> None:
        """Reserved for key rotation; re-encrypt all records via ConfigService."""
        raise VaultError("Key rotation requires an explicit re-encryption workflow")

    def key_backup(self, destination: Path) -> Path:
        """Copy the key file to an operator-chosen secure location."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.key_path.read_bytes())
        try:
            os.chmod(destination, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        return destination
