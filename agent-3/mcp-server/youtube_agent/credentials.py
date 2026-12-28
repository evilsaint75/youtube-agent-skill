"""Fail-closed storage for local Google OAuth credentials.

Only OS-backed keyring implementations are accepted. This module deliberately
has no file, environment-variable, SQLite, or in-memory persistence fallback.
"""
from __future__ import annotations

import hashlib
import importlib
from typing import Any

_SERVICE_NAME = "youtube-agent-3/google-oauth/v1"
_SUPPORTED_BACKENDS = {
    ("keyring.backends.macOS", "Keyring"),
    ("keyring.backends.Windows", "WinVaultKeyring"),
    ("keyring.backends.SecretService", "Keyring"),
}


class CredentialVaultError(RuntimeError):
    """Raised when secure credential storage is unavailable or fails."""


def _credential_key(account_subject: str, channel_id: str) -> str:
    """Return an opaque, stable key without exposing account/channel identifiers."""
    for label, value in (("account subject", account_subject), ("channel ID", channel_id)):
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError(f"{label} must be a non-empty trimmed string")
        if len(value) > 512 or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError(f"{label} contains invalid characters or is too long")
    digest = hashlib.sha256(
        f"{account_subject}\0{channel_id}".encode()
    ).hexdigest()
    return f"google-oauth:{digest}"


class KeyringCredentialVault:
    """Store opaque credential payloads in a supported operating-system vault.

    The account subject must be an authenticated Google OIDC subject and the
    channel ID must already have been resolved from the authenticated account.
    This class does not validate either identity; callers own that trust step.
    """

    def __init__(self, keyring_module: Any | None = None) -> None:
        try:
            module = keyring_module or importlib.import_module("keyring")
            backend = module.get_keyring()
            backend_type = (type(backend).__module__, type(backend).__name__)
            if backend_type not in _SUPPORTED_BACKENDS:
                raise CredentialVaultError(
                    "No supported operating-system credential vault is available"
                )
            priority = backend.priority
            if callable(priority):
                priority = priority()
            if not isinstance(priority, (int, float)) or priority <= 0:
                raise CredentialVaultError(
                    "No supported operating-system credential vault is available"
                )
        except CredentialVaultError:
            raise
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise CredentialVaultError(
                "No supported operating-system credential vault is available"
            ) from None

        self._keyring = module

    def set(self, account_subject: str, channel_id: str, credential_payload: str) -> None:
        """Persist an opaque serialized credential payload in the OS vault."""
        username = _credential_key(account_subject, channel_id)
        if not isinstance(credential_payload, str) or not credential_payload:
            raise ValueError("credential payload must be a non-empty string")
        try:
            self._keyring.set_password(_SERVICE_NAME, username, credential_payload)
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise CredentialVaultError("Secure credential storage failed") from None

    def get(self, account_subject: str, channel_id: str) -> str | None:
        """Retrieve a credential payload, or None when no entry exists."""
        username = _credential_key(account_subject, channel_id)
        try:
            return self._keyring.get_password(_SERVICE_NAME, username)
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise CredentialVaultError("Secure credential retrieval failed") from None

    def delete(self, account_subject: str, channel_id: str) -> bool:
        """Delete a stored credential; return False when no entry exists."""
        username = _credential_key(account_subject, channel_id)
        try:
            self._keyring.delete_password(_SERVICE_NAME, username)
            return True
        except Exception as exc:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            errors = getattr(self._keyring, "errors", None)
            missing_type = getattr(errors, "PasswordDeleteError", ())
            if missing_type and isinstance(exc, missing_type):
                return False
            raise CredentialVaultError("Secure credential deletion failed") from None


    def set_application_secret(self, secret: str) -> None:
        """Store the desktop OAuth client secret in the OS vault."""
        if not isinstance(secret, str) or not secret or len(secret) > 4096 or secret != secret.strip():
            raise ValueError("application secret must be a non-empty trimmed string")
        try:
            self._keyring.set_password(_SERVICE_NAME, "google-oauth:desktop-client-secret", secret)
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise CredentialVaultError("Secure application-secret storage failed") from None

    def get_application_secret(self) -> str | None:
        """Retrieve the desktop OAuth client secret from the OS vault."""
        try:
            return self._keyring.get_password(_SERVICE_NAME, "google-oauth:desktop-client-secret")
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise CredentialVaultError("Secure application-secret retrieval failed") from None
