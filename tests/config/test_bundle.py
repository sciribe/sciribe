"""The installed app's bundled programs and TeX files (PLAN.md Phase 12)."""

import sys

from sciribe.config import bundle


def _frozen(monkeypatch, root):
    monkeypatch.setattr(bundle, "FROZEN", True)
    monkeypatch.setattr(sys, "_MEIPASS", str(root), raising=False)


def test_from_source_nothing_is_bundled():
    assert bundle.bundle_dir() is None
    assert bundle.bundled_program("tectonic") == ""
    assert bundle.tectonic_env() is None


def test_bundled_program_in_bin_or_beside_the_app(monkeypatch, tmp_path):
    _frozen(monkeypatch, tmp_path)
    name = "tectonic.exe" if bundle.WINDOWS else "tectonic"
    assert bundle.bundled_program("tectonic") == ""
    (tmp_path / name).write_text("x")
    assert bundle.bundled_program("tectonic") == str(tmp_path / name)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / name).write_text("x")
    assert bundle.bundled_program("tectonic") == str(tmp_path / "bin" / name)


def test_tex_files_copied_once_per_version(monkeypatch, tmp_path):
    root, home = tmp_path / "app", tmp_path / "home ø"
    seed = root / "tectonic-cache"
    (seed / "files").mkdir(parents=True)
    (seed / "files" / "a.sty").write_text("a")
    (seed / "VERSION").write_text("Tectonic 0.17.0 seeded\n")
    _frozen(monkeypatch, root)
    monkeypatch.setenv("SCIRIBE_HOME", str(home))
    env = bundle.tectonic_env()
    target = home / "state" / "tectonic-cache"
    assert env["TECTONIC_CACHE_DIR"] == str(target)
    assert (target / "files" / "a.sty").read_text() == "a"
    assert (target / ".seeded-Tectonic-0.17.0-seeded").exists()
    (target / "files" / "a.sty").write_text("used")  # not copied again
    bundle.tectonic_env()
    assert (target / "files" / "a.sty").read_text() == "used"
    (seed / "VERSION").write_text("Tectonic 0.18.0 seeded\n")  # a new app: copied again
    bundle.tectonic_env()
    assert (target / "files" / "a.sty").read_text() == "a"


def test_hidden_only_on_windows():
    assert bool(bundle.hidden()) == bundle.WINDOWS
