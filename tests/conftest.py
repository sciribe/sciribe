import pytest


@pytest.fixture(autouse=True)
def _own_settings_folder(tmp_path_factory, monkeypatch) -> None:
    """Tests never read or write the user's real settings."""
    monkeypatch.setenv("SCIRIBE_HOME", str(tmp_path_factory.mktemp("sciribe-home")))
    for name in ("SCIRIBE_OLLAMA_HOST", "SCIRIBE_TECTONIC"):
        monkeypatch.delenv(name, raising=False)


class MemoryKeyring:
    """A keychain that forgets everything when the test ends."""

    priority = 1

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, user: str) -> str | None:
        return self.items.get((service, user))

    def set_password(self, service: str, user: str, password: str) -> None:
        self.items[(service, user)] = password

    def delete_password(self, service: str, user: str) -> None:
        from keyring.errors import PasswordDeleteError

        if self.items.pop((service, user), None) is None:
            raise PasswordDeleteError("not found")


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch) -> MemoryKeyring:
    """Tests never touch the computer's real keychain."""
    import keyring

    ring = MemoryKeyring()
    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring, name, getattr(ring, name))
    return ring
