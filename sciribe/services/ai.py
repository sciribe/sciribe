"""Runs AI actions through the chosen provider (PLAN.md §2.4, §8); both come from
their registries (§11.2)."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from sciribe.core.actions import ACTIONS
from sciribe.core.ai import footnotes, prompts
from sciribe.core.ai.availability import needs_internet, offline_reason
from sciribe.core.ai.blocks import PICTURE_MIMES
from sciribe.core.ai.context import PaperContext, budget, trim
from sciribe.core.ai.model_ranking import (
    Ranking,
    params_from_text,
    rank,
    recommended_model,
    with_downloads,
)
from sciribe.core.ai.providers import (
    PROVIDERS,
    AIProvider,
    OllamaProvider,
    ProviderError,
    ProviderUnavailable,
    Usage,
)
from sciribe.core.ai.providers.base import REQUEST_THINKING, Picture
from sciribe.core.ai.providers.catalog import BY_KEY
from sciribe.core.document.diff import Segment, word_diff
from sciribe.core.language import get_language
from sciribe.core.text import tx
from sciribe.services.secrets import Secrets
from sciribe.services.settings import SettingsService
from sciribe.services.system import total_memory

if TYPE_CHECKING:
    from sciribe.services.connection import ConnectionMonitor
    from sciribe.services.models import ModelTools
    from sciribe.services.ollama_manager import OllamaManager
    from sciribe.services.usage import UsageLog

T = TypeVar("T")


RECOMMENDED = "recommended"  # the model setting's default: the provider's recommended model
SMALL_NOTE_B = 7.0  # below this many billion parameters, answers get a note to check them

# The tasks that write text (Phase 6 step 6e-1): with Thinking on Auto a cloud model thinks
# its own way for these, and is set to Off for finding, judging, answering and the rest
# (as good or better in the model tests, with 2–5 times fewer tokens). `ask` requests
# (the steps of the citing actions and the review) write only in the review's text.
WRITING = frozenset({"refine", "elaborate", "refine_cite"})
WRITING_STEPS = frozenset({"review_write"})


def thinking_for(setting: str, local: bool, writes: bool) -> str:
    """The Thinking setting a request is sent with: Off and On as chosen; Auto is Off
    for models on this computer (thinking took minutes an answer in the tests, no better)
    and for cloud models except when writing, where the model's own default is kept."""
    if setting != "auto":
        return setting
    return "auto" if writes and not local else "off"


@dataclass
class Suggestion:
    original: str
    revised: str
    segments: list[Segment]
    seconds: float
    usage: Usage = Usage()  # tokens used, for the usage count (PLAN.md §8.2)


@dataclass
class Answer:
    """An answer shown in the side panel (Explain, Ask)."""

    text: str
    seconds: float
    usage: Usage = Usage()


@dataclass
class NotReady:
    """Why AI can't be used yet, and the setup guide's page that fixes it (PLAN.md §8.2)."""

    page: str  # "cloud" or "local"
    reason: str


class AIService:
    def __init__(
        self,
        provider: AIProvider | None = None,
        settings: SettingsService | None = None,
        secrets: Secrets | None = None,
    ) -> None:
        self.provider = provider or PROVIDERS.get("ollama")()
        self.secrets = secrets or Secrets()
        self.ollama: OllamaManager | None = None  # starts Ollama when it is needed
        self.models: ModelTools | None = None  # downloads and model tests
        self.usage: UsageLog | None = None  # the token usage meter
        self.connection: ConnectionMonitor | None = None  # knows when Sciribe is offline
        self.prompts_folder: Path | None = None  # the user's own prompts, if any
        if settings:
            self.settings = settings
            self._apply_settings()
            settings.bus.subscribe("settings.changed", self._settings_changed)

    def _apply_settings(self) -> None:
        """The provider chosen in Settings, set up from its settings and its key."""
        ai = self.settings.get("ai")
        key = self.provider_key
        if not isinstance(self.provider, PROVIDERS.get(key)):
            self.provider = PROVIDERS.get(key)()
        self.provider.model = self._model_for(key, ai.model)
        self.provider.timeout = float(ai.timeout_seconds)
        self.provider.thinking = ai.thinking
        if isinstance(self.provider, OllamaProvider):
            self.provider.num_ctx = ai.context_tokens
            self.provider.host = self.settings.get("ollama").host
        else:
            self.provider.api_key = self.secrets.get(key) or ""

    @staticmethod
    def _model_for(key: str, setting: str) -> str:
        """The model to use: the one chosen, or with *recommended* (the default) the
        provider's recommended model, for Ollama the one for this computer's memory
        (Phase 6 step 6e-2)."""
        if setting != RECOMMENDED:
            return setting
        return recommended_model(key, total_memory()) or PROVIDERS.get(key)().model

    @property
    def provider_key(self) -> str:
        """The chosen provider, if Sciribe knows it and has its adapter; else Ollama."""
        key = self.settings.get("ai").provider
        known = key in BY_KEY and key in PROVIDERS and not BY_KEY[key].later
        return key if known else "ollama"

    def choose_provider(self, key: str) -> None:
        """Switch provider, with its default model (the model names differ)."""
        if key == self.settings.get("ai").provider:
            return
        self.settings.set("ai", ("model",), RECOMMENDED)
        self.settings.set("ai", ("provider",), key)

    def key_changed(self, provider: str) -> None:
        """A key was saved or removed in the keychain: use it from now on."""
        if provider == self.provider_key:
            self._apply_settings()
            # The windows check again whether AI is set up (a key is not a settings file).
            self.settings.bus.publish("settings.changed", file="ai", path=("key",))

    def _settings_changed(self, file: str, path: tuple) -> None:
        if file in ("ai", "ollama"):
            self._apply_settings()

    @property
    def model(self) -> str:
        return self.provider.model

    async def _with_ollama(self, call: Callable[[], Awaitable[T]]) -> T:
        """Run `call`; if Ollama is chosen and not running, start it and try once more
        (PLAN.md §8.3, *Start Ollama when needed*)."""
        try:
            return await call()
        except ProviderUnavailable:
            local = isinstance(self.provider, OllamaProvider)
            if not (local and self.ollama and await self.ollama.ensure_running()):
                raise
        return await call()

    async def installed_models(self) -> list[str]:
        """The chosen provider's models; raises ProviderError if it is not reachable."""
        return await self._with_ollama(self.provider.list_models)

    async def ranked_models(self) -> Ranking:
        """The chosen provider's models, rated, the best few first (PLAN.md §8.4)."""
        infos = await self._with_ollama(self.provider.model_infos)
        memory = total_memory()
        if self.provider_key == "ollama":  # the tested ones not installed, to download
            infos = with_downloads(infos, memory)
        return rank(self.provider_key, infos, memory)

    async def small_model(self) -> bool:
        """Whether the active model is a small local one (under SMALL_NOTE_B billion
        parameters): its answers get a note to check them (PLAN.md §8.5). Cloud models
        and models of unknown size get none."""
        if not isinstance(self.provider, OllamaProvider):
            return False
        try:
            infos = await self.provider.model_infos()
        except ProviderError:
            infos = []
        names = (self.model, f"{self.model}:latest")
        params = next((i.params_b for i in infos if i.name in names), None)
        if params is None:
            params = params_from_text(self.model)
        return params is not None and params < SMALL_NOTE_B

    def needs_internet(self) -> bool:
        """Whether any action could need the internet now (PLAN.md §2.8): with a cloud
        model all do; with a local one, those that search the citation sources."""
        return any(
            needs_internet(local=self.provider.local, needs_sources=ACTIONS.get(k).needs_sources)
            for k in ACTIONS
        )

    def offline_reasons(self) -> dict[str, str]:
        """{action: why it can't run} while offline; empty while online."""
        if not (self.connection and self.connection.offline):
            return {}
        name = BY_KEY[self.provider_key].company
        reasons = {}
        for key in ACTIONS:
            why = offline_reason(
                local=self.provider.local,
                needs_sources=ACTIONS.get(key).needs_sources,
                provider=name,
            )
            if why:
                reasons[key] = why
        return reasons

    def _thinking(self, writes: bool) -> None:
        """Set the Thinking for the request about to be made (its task, Auto chosen)."""
        settings = getattr(self, "settings", None)  # none in some tests
        setting = settings.get("ai").thinking if settings else "auto"
        REQUEST_THINKING.set(thinking_for(setting, self.provider.local, writes))

    async def ask(self, action: str, system: str, user: str) -> str:
        """One request with an action's own prompts (the citation actions, step 8): the
        answer's text, its tokens counted."""
        self._thinking(action in WRITING_STEPS)
        reply = await self._with_ollama(lambda: self.provider.chat(system, user, temperature=0.2))
        self.count(action, reply.usage)
        return reply.text

    async def ask_seeing(self, action: str, system: str, user: str, picture: Picture) -> str:
        """One request with a picture sent along (a model that sees images): the
        answer's text, its tokens counted."""

        async def collect() -> tuple[str, Usage]:
            text, usage = "", Usage()
            async for chunk in self.provider.stream(
                system, user, temperature=0.1, pictures=[picture]
            ):
                text += chunk.text or ""
                if chunk.usage:
                    usage = chunk.usage
            return text, usage

        text, usage = await self._with_ollama(collect)
        self.count(action, usage)
        return text

    def system_prompt(self, key: str) -> str:
        """A prompt file's system text (the user's copy when there is one)."""
        return prompts.load(key, self.prompts_folder).system

    def count(self, action: str, usage: Usage, requests: int = 1) -> None:
        """Add an answer's tokens to the usage meter (PLAN.md §8.2)."""
        if self.usage:
            self.usage.record(self.provider_key, self.model, action, usage, requests=requests)

    async def readiness(self) -> NotReady | None:
        """None when AI can be used now: a cloud provider with its key, or Ollama
        running (started if need be) with the chosen model installed."""
        info = BY_KEY[self.provider_key]
        if not info.local:
            if not self.secrets.has(info.key):
                return NotReady("cloud", tx("ai.sciribe_has_no_api_key", name=info.name))
            return None
        try:
            models = await self.installed_models()
        except ProviderError as exc:
            status = await self.ollama.status() if self.ollama else None
            if status and status.state == "missing":
                return NotReady("local", tx("ai.ollama_is_not_installed_on"))
            return NotReady("local", status.message if status and status.message else str(exc))
        if not models:
            return NotReady("local", tx("ai.no_model_is_installed_in"))
        if self.model not in models and f"{self.model}:latest" not in models:
            return NotReady("local", tx("ai.the_model_is_not_installed", model=self.model))
        return None

    async def check_ollama(self, host: str) -> str:
        """Ollama's version at `host`; raises ProviderError, worded for the user."""
        return await self.provider.version(host)

    def prompt_for(
        self,
        key: str,
        selection: str,
        context: PaperContext | None,
        request: str = "",
        latex: bool = False,
        pieces: bool = False,
        style: str = "",
        sources: str = "",
    ) -> tuple[str, str]:
        """The action's (system, user) messages: its prompt file with the selection and
        the paper's context, trimmed to the budget (PLAN.md §8.5). Raises PromptError or
        SelectionTooLong, worded for the user. `latex`: the passage is LaTeX source,
        selected in the LaTeX view; `pieces`: Word-view text holding LaTeX pieces;
        `sources`: the papers Refine & cite may cite."""
        prompt = prompts.load(key, self.prompts_folder)
        window = self.provider.num_ctx if isinstance(self.provider, OllamaProvider) else None
        sent = trim(context or PaperContext(), budget(selection + request + sources, window))
        note = prompts.LATEX_NOTE if latex else prompts.PIECES_NOTE if pieces else ""
        if not latex and footnotes.has_markers(selection):  # step 7a-2
            note = f"{note}\n{footnotes.NOTE}" if note else footnotes.NOTE
        if style:  # the forms to write in (core/structures.py)
            note = f"{note}\n{style}" if note else style
        if context and context.language:  # Phase 8c: the paper's language, by name
            language = get_language(context.language).ai_note
            note = f"{note}\n{language}" if note else language
        system = f"{prompt.system}\n{note}" if note else prompt.system
        user = prompt.render(
            selection=selection, context=sent.render(), request=request, sources=sources
        )
        return system, user

    async def run_action(
        self,
        key: str,
        selection: str,
        context: PaperContext | None = None,
        latex: bool = False,
        pieces: bool = False,
        style: str = "",
        sources: str = "",
        request: str = "",
    ) -> Suggestion:
        """Run a registered action on the selection; the result as a suggested change.
        `sources`: the papers Refine & cite may cite; `request`: what else the prompt
        takes (Fix with AI: TeX's message)."""
        action = ACTIONS.get(key)
        started = time.perf_counter()
        system, user = self.prompt_for(
            key,
            selection,
            context,
            request=request,
            latex=latex,
            pieces=pieces,
            style=style,
            sources=sources,
        )
        self._thinking(key in WRITING)
        reply = await self._with_ollama(lambda: self.provider.chat(system, user))
        self.count(key, reply.usage)
        revised = action.clean_result(reply.text, selection)
        return Suggestion(
            selection,
            revised,
            word_diff(selection, revised),
            time.perf_counter() - started,
            reply.usage,
        )

    async def stream_action(
        self,
        key: str,
        selection: str,
        context: PaperContext | None = None,
        on_text: Callable[[str], None] | None = None,
        on_thinking: Callable[[bool], None] | None = None,
        request: str = "",
        latex: bool = False,
        pieces: bool = False,
        style: str = "",
        pictures: Sequence[Picture] = (),
    ) -> Answer:
        """Run an action whose answer is shown as it is written (PLAN.md §8.5): `on_text`
        gets the whole answer so far after each piece. Cancelling the task stops the
        model. `on_thinking(True)` when the model starts thinking, `(False)` when its
        answer starts. `request`: Ask's free text; `pictures`: the selection's images,
        for a model that sees them (step 6a-1b)."""
        action = ACTIONS.get(key)
        started = time.perf_counter()
        system, user = self.prompt_for(key, selection, context, request, latex, pieces, style)

        async def collect() -> tuple[str, Usage]:
            text, usage, thinking = "", Usage(), False
            extra = {"pictures": pictures} if pictures else {}
            async for chunk in self.provider.stream(system, user, **extra):
                if chunk.thinking != thinking and (chunk.thinking or chunk.text):
                    thinking = chunk.thinking
                    if on_thinking:
                        on_thinking(thinking)
                if chunk.text:
                    text += chunk.text
                    if on_text:
                        on_text(text)
                if chunk.usage:
                    usage = chunk.usage
            return text, usage

        self._thinking(key in WRITING)
        text, usage = await self._with_ollama(collect)
        self.count(key, usage)
        return Answer(action.clean_result(text, selection), time.perf_counter() - started, usage)

    async def pictures_seen(self) -> set[str]:
        """The kinds of picture the model can be sent (step 6a-1b): none for a model
        that can't see images."""
        sees = getattr(self.provider, "sees", None)
        if sees is None:
            return set()
        return {mime for mime in PICTURE_MIMES if await sees(mime)}

    async def elaborate(self, selection: str, context: PaperContext | None = None) -> Suggestion:
        return await self.run_action("elaborate", selection, context)
