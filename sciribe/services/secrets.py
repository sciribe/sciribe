"""API keys in the operating system's keychain (PLAN.md §8.1): the macOS Keychain, the
Windows Credential Manager or the Linux Secret Service. Never in a file: without a
keychain the key is not saved and the user is told why."""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from sciribe.core.text import tx

SERVICE = "Sciribe"


class SecretsError(RuntimeError):
    """The keychain could not be used; worded for the user."""


NO_KEYCHAIN = tx("secrets.sciribe_could_not_use_this")


class Secrets:
    """One API key per provider, under the service name "Sciribe"."""

    def __init__(self, service: str = SERVICE) -> None:
        self.service = service

    @staticmethod
    def _account(provider: str) -> str:
        return f"{provider}-api-key"

    def get(self, provider: str) -> str | None:
        try:
            return keyring.get_password(self.service, self._account(provider))
        except KeyringError:
            return None

    def has(self, provider: str) -> bool:
        return bool(self.get(provider))

    def set(self, provider: str, key: str) -> None:
        key = key.strip()
        if not key:
            raise SecretsError(tx("secrets.the_key_is_empty"))
        try:
            keyring.set_password(self.service, self._account(provider), key)
        except KeyringError as exc:
            raise SecretsError(NO_KEYCHAIN) from exc
        if self.get(provider) != key:  # a keychain that does not store (the null backend)
            raise SecretsError(NO_KEYCHAIN)

    def delete(self, provider: str) -> None:
        try:
            keyring.delete_password(self.service, self._account(provider))
        except PasswordDeleteError:
            pass  # there was none
        except KeyringError as exc:
            raise SecretsError(NO_KEYCHAIN) from exc

    @staticmethod
    def masked(key: str) -> str:
        """Enough of a key to recognise it: its start and last four characters."""
        if len(key) <= 12:
            return "•" * 8
        return f"{key[:4]}…{key[-4:]}"
