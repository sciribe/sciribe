"""The AI is told the paper's language by name (Phase 8c)."""

from sciribe.config.store import SettingsStore
from sciribe.core.ai.context import PaperContext
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService
from sciribe.services.settings import SettingsService


def test_the_paper_language_is_named(tmp_path):
    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    ai = AIService(settings=settings)
    system, user = ai.prompt_for("refine", "Ein Satz.", PaperContext(title="T", language="de-DE"))
    assert "written in German. Write your answer in German" in system
    assert "German" not in user
    gb, _ = ai.prompt_for("refine", "A colour.", PaperContext(language="en-GB"))
    assert "British spelling" in gb
    nn, _ = ai.prompt_for("refine", "Ei setning.", PaperContext(language="nn-NO"))
    assert "Norwegian Bokmål" in nn
    plain, _ = ai.prompt_for("refine", "A sentence.", PaperContext())
    assert "written in" not in plain
