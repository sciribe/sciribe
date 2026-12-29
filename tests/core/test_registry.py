import pytest

from sciribe.core.actions import ACTIONS
from sciribe.core.ai.providers import PROVIDERS, OllamaError, OllamaProvider, ProviderError
from sciribe.core.citations import CITATION_SOURCES
from sciribe.core.io import EXPORTERS, IMPORTERS
from sciribe.core.latex.compilers import COMPILERS
from sciribe.core.latex.templates import TEMPLATES, get_template
from sciribe.core.registry import Registry


def test_a_registry_registers_finds_and_lists_its_modules() -> None:
    things: Registry[int] = Registry("thing")
    things.register("one", 1)
    things.register("two", 2)
    assert things.get("one") == 1 and things["two"] == 2 and "one" in things
    assert things.keys() == ["one", "two"] and len(things) == 2
    assert things.get("three", None) is None
    with pytest.raises(KeyError, match="There is no thing called 'three'"):
        things.get("three")
    with pytest.raises(ValueError, match="already a thing called 'one'"):
        things.register("one", 3)


def test_the_modules_of_phase_1_are_registered() -> None:
    assert PROVIDERS.get("ollama") is OllamaProvider
    assert issubclass(OllamaError, ProviderError)  # callers catch any provider's errors
    elaborate = ACTIONS.get("elaborate")
    assert elaborate.name == "Elaborate" and elaborate.result == "tracked-change"
    assert COMPILERS.get("tectonic").name == "Tectonic"
    assert TEMPLATES.keys()[0] == "ieee-conference"
    assert "article-two-columns-a4" in TEMPLATES.keys()  # step 7b-1
    assert get_template("no-such-template").key == "ieee-conference"


def test_the_registries_of_later_phases_start_empty() -> None:
    assert len(IMPORTERS) == len(EXPORTERS) == len(CITATION_SOURCES) == 0
