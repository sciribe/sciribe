"""The installed app's self-test (PLAN.md Phase 12): from source the bundle checks fail
and the rest passes."""

import shutil

import pytest

from sciribe.services import self_test


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no Tectonic")
def test_self_test_from_source(tmp_path, monkeypatch):
    monkeypatch.setenv("SCIRIBE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    assert self_test.main(str(tmp_path / "out")) == 1  # nothing bundled
    report = (tmp_path / "out" / "self-test.txt").read_text(encoding="utf-8")
    assert "FAIL bundled Tectonic" in report
    for step in ("export pdf", "export docx", "export latex", "import docx", "import latex"):
        assert f"ok   {step}" in report
