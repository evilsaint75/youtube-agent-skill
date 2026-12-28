from types import SimpleNamespace

import pytest

from youtube_agent.credentials import CredentialVaultError, KeyringCredentialVault


class FakeBackend:
    @property
    def priority(self):
        return 1


FakeBackend.__module__ = "keyring.backends.macOS"
FakeBackend.__name__ = "Keyring"


class FakeKeyring:
    def __init__(self):
        self.backend = FakeBackend()
        self.entries = {}
        self.errors = SimpleNamespace(PasswordDeleteError=KeyError)

    def get_keyring(self):
        return self.backend

    def set_password(self, service, username, password):
        self.entries[(service, username)] = password

    def get_password(self, service, username):
        return self.entries.get((service, username))

    def delete_password(self, service, username):
        del self.entries[(service, username)]


def test_credentials_are_stored_and_retrieved_from_os_keyring_adapter():
    keyring = FakeKeyring()
    vault = KeyringCredentialVault(keyring)
    payload = '{"refresh_token":"synthetic-refresh-token"}'

    vault.set("google-subject-a", "channel-a", payload)

    assert vault.get("google-subject-a", "channel-a") == payload
    assert vault.get("google-subject-b", "channel-a") is None


def test_credentials_are_isolated_by_account_and_channel():
    keyring = FakeKeyring()
    vault = KeyringCredentialVault(keyring)
    vault.set("account-a", "channel-a", "credential-a")
    vault.set("account-a", "channel-b", "credential-b")
    vault.set("account-b", "channel-a", "credential-c")

    assert vault.get("account-a", "channel-a") == "credential-a"
    assert vault.get("account-a", "channel-b") == "credential-b"
    assert vault.get("account-b", "channel-a") == "credential-c"
    assert len(keyring.entries) == 3


def test_delete_only_removes_the_selected_account_channel_credential():
    keyring = FakeKeyring()
    vault = KeyringCredentialVault(keyring)
    vault.set("account-a", "channel-a", "credential-a")
    vault.set("account-a", "channel-b", "credential-b")

    assert vault.delete("account-a", "channel-a") is True
    assert vault.delete("account-a", "channel-a") is False
    assert vault.get("account-a", "channel-a") is None
    assert vault.get("account-a", "channel-b") == "credential-b"


@pytest.mark.parametrize("subject,channel", [
    ("", "channel-a"),
    (" account-a", "channel-a"),
    ("account-a", ""),
    ("account-a", "channel\n-a"),
    ("x" * 513, "channel-a"),
])
def test_identity_components_are_validated(subject, channel):
    vault = KeyringCredentialVault(FakeKeyring())
    with pytest.raises(ValueError):
        vault.get(subject, channel)


def test_empty_credential_payload_is_rejected():
    vault = KeyringCredentialVault(FakeKeyring())
    with pytest.raises(ValueError, match="non-empty"):
        vault.set("account-a", "channel-a", "")


def test_unsupported_or_plaintext_backend_fails_closed():
    class PlaintextBackend:
        priority = 1

    keyring = FakeKeyring()
    keyring.backend = PlaintextBackend()

    with pytest.raises(CredentialVaultError, match="operating-system"):
        KeyringCredentialVault(keyring)


def test_backend_with_zero_priority_fails_closed():
    class UnavailableBackend:
        priority = 0

    UnavailableBackend.__module__ = "keyring.backends.macOS"
    UnavailableBackend.__name__ = "Keyring"
    keyring = FakeKeyring()
    keyring.backend = UnavailableBackend()

    with pytest.raises(CredentialVaultError, match="operating-system"):
        KeyringCredentialVault(keyring)


def test_keyring_failures_are_redacted():
    class BrokenKeyring(FakeKeyring):
        def set_password(self, service, username, password):
            raise RuntimeError("synthetic-secret-value")

    vault = KeyringCredentialVault(BrokenKeyring())
    with pytest.raises(CredentialVaultError) as error:
        vault.set("account-a", "channel-a", "synthetic-secret-value")

    assert "synthetic-secret-value" not in str(error.value)


def test_application_secret_is_stored_separately_in_os_keyring():
    keyring = FakeKeyring()
    vault = KeyringCredentialVault(keyring)
    vault.set_application_secret("synthetic-desktop-secret")
    assert vault.get_application_secret() == "synthetic-desktop-secret"
    assert len(keyring.entries) == 1
