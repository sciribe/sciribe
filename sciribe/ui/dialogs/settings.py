"""The Settings window (PLAN.md §10): every section, with those whose features
arrive later shown greyed out with their phase. Changes apply at once and are
written to the user's settings files.
"""

from __future__ import annotations

import json

from nicegui import background_tasks, ui

from sciribe.config.folders import default_save_folder
from sciribe.config.paths import config_dir
from sciribe.core import shortcuts
from sciribe.core.ai.providers import OllamaProvider, ProviderError
from sciribe.core.ai.providers.catalog import BY_KEY, CATALOG
from sciribe.core.citations import literature
from sciribe.core.citations.sources import SOURCES
from sciribe.core.language import LANGUAGES
from sciribe.core.text import tx
from sciribe.services.ai import AIService
from sciribe.services.secrets import Secrets, SecretsError
from sciribe.services.settings import SettingsService
from sciribe.services.statistics import STATS
from sciribe.services.support import SupportRecord
from sciribe.services.system import REVEAL_LABEL, open_link, reveal
from sciribe.ui.components.elements import Shortcuts
from sciribe.ui.dialogs.ai_parts import AIParts
from sciribe.ui.dialogs.licence import show_privacy
from sciribe.ui.safe import q
from sciribe.ui.shell.keys import MAC, key_text
from sciribe.ui.theme import HtmlButton, Text, app_icon

# key, label, phase note (None: works now)
SECTIONS: list[tuple[str, str, str | None]] = [
    (key, tx(f"settings.section.{key}"), None)
    for key in (
        "general",
        "saving",
        "editor",
        "ai",
        "ollama",
        "references",
        "plugins",
        "shortcuts",
        "privacy",
    )
]

# The literature sources that can be switched off (PLAN.md §3, step 7a).
LITERATURE = [
    (
        "openalex",
        "OpenAlex",
        tx("settings.source.openalex"),
    ),
    ("arxiv", "arXiv", tx("settings.source.arxiv")),
    ("pubmed", "PubMed", tx("settings.source.pubmed")),
    ("semantic_scholar", "Semantic Scholar", tx("settings.source.semantic_scholar")),
    ("openlibrary", "Open Library", tx("settings.source.openlibrary")),
]

CONTEXT_SIZES = [2048, 4096, 8192, 16384, 32768, 65536, 131072]


class SettingsDialog(AIParts):
    def __init__(
        self,
        settings: SettingsService,
        ai: AIService,
        section: str = "general",
        focus: str = "",
    ):
        self.settings = settings
        self.focus = focus  # a plugin's key: its row marked and its switch focused
        self.ai = ai
        self.section = section
        self.nav: dict[str, HtmlButton] = {}
        self.recording: str | None = None  # the action whose new keys are awaited
        self.key_message: tuple[str, str] | None = None  # (action, why the keys can't be used)
        with ui.dialog() as self.dialog, ui.card().classes("sc-settings"):
            with ui.element("nav").classes("sc-settings-nav"):
                Text("h2", tx("settings.settings"))
                for key, label, soon in SECTIONS:
                    button = HtmlButton(label, lambda k=key: self.show(k), classes="sc-nav-item")
                    if soon:
                        button.classes("later").props(f'title="{q(soon)}"')
                    self.nav[key] = button
            with ui.element("div").classes("sc-settings-main"):
                with ui.element("div").classes("sc-settings-head"):
                    self.title = Text("h3", "")
                    with HtmlButton("", self.dialog.close, classes="tb icon").props(
                        f'aria-label="{q(tx("settings.close_aria"))}" '
                        f'title="{q(tx("settings.close_tip"))}"'
                    ):
                        ui.html(app_icon("dismiss", 18), sanitize=False).style("display:flex")
                self.body = ui.element("div").classes("sc-settings-body")
                # Outside the body, which is rebuilt on each change.
                self.recorder = Shortcuts(on_recorded=self._recorded)
        self.dialog.on("hide", self.dialog.delete)
        self.show(section)
        self.dialog.open()

    # ------------------------------------------------------------ framework
    def show(self, key: str) -> None:
        self.section = key
        label, soon = next((label, soon) for k, label, soon in SECTIONS if k == key)
        for k, button in self.nav.items():
            if k == key:
                button.classes(add="on")
            else:
                button.classes(remove="on")
        self.title.text = label
        self.body.clear()
        with self.body:
            if soon:
                Text("div", tx("settings.these_are_the_settings_it", soon=soon)).classes(
                    "sc-set-banner"
                )
            getattr(self, f"_{key}")()

    def redraw(self) -> None:
        self.show(self.section)

    def _set_ai_read(self, on: bool) -> None:
        """Off also forgets the Yes given at an upload, so on again asks (the user,
        2026-12-22)."""
        if not on:
            self._set("app", ("templates", "ai_agreed"), False, redraw=False)
        self._set("app", ("templates", "ai_read"), on)

    def _phase_note(self) -> str | None:
        return next(s for k, _, s in SECTIONS if k == self.section)

    # ------------------------------------------------------------ sections
    def _general(self) -> None:
        new = self.settings.get("app").new_documents
        system = self.settings.system_language().name
        languages = {"system": tx("settings.follow_computer", language=system)}
        languages |= {code: language.name for code, language in LANGUAGES.items()}
        Text("div", tx("settings.new_documents")).classes("sc-set-group")
        with self._row(
            tx("settings.language"),
            tx("settings.sets_spellcheck_hyphenation_and_the"),
            file="app",
            path=("new_documents", "language"),
        ):
            self._select(
                languages,
                new.language,
                lambda e: self._set("app", ("new_documents", "language"), e.value),
            )
        with self._row(
            tx("settings.check_spelling"), file="app", path=("new_documents", "spellcheck")
        ):
            ui.switch(
                value=new.spellcheck,
                on_change=lambda e: self._set("app", ("new_documents", "spellcheck"), e.value),
            )
        with self._row(tx("settings.open_in"), file="app", path=("new_documents", "view")):
            self._select(
                {"word": tx("settings.word_view"), "latex": tx("settings.latex_view")},
                new.view,
                lambda e: self._set("app", ("new_documents", "view"), e.value),
            )

        Text("div", tx("settings.reviewing")).classes("sc-set-group")
        with self._row(
            tx("settings.your_name"),
            tx("settings.written_into_your_tracked_changes"),
            file="app",
            path=("review", "your_name"),
        ):
            name = self.settings.get("app").review.your_name
            self._input(
                name,
                lambda v: (
                    v.strip() != name and self._set("app", ("review", "your_name"), v.strip())
                ),
                placeholder=tx("settings.your_full_name"),
            )

    def _saving(self) -> None:
        saving = self.settings.get("app").saving
        with self._row(
            tx("settings.autosave"),
            tx("settings.saves_soon_after_you_stop"),
            file="app",
            path=("saving", "autosave"),
        ):
            ui.switch(
                value=saving.autosave,
                on_change=lambda e: self._set("app", ("saving", "autosave"), e.value),
            )
        with self._row(
            tx("settings.save_after_you_stop_typing"),
            file="app",
            path=("saving", "autosave_delay_seconds"),
            inactive=None if saving.autosave else tx("settings.turn_on_autosave_to_choose"),
        ):
            self._select(
                {s: f"{s} s" for s in sorted({3, 10, 30, 60, saving.autosave_delay_seconds})},
                saving.autosave_delay_seconds,
                lambda e: self._set("app", ("saving", "autosave_delay_seconds"), e.value),
            )
        with self._row(
            tx("settings.folder_for_new_documents"),
            tx("settings.suggested_on_a_document_s", default_save_folder=default_save_folder()),
            file="app",
            path=("saving", "folder"),
        ):
            self._input(
                saving.folder,
                lambda v: (
                    v.strip() != saving.folder and self._set("app", ("saving", "folder"), v.strip())
                ),
                placeholder=str(default_save_folder()),
            )
        with self._row(
            tx("settings.recovery_copy"),
            tx("settings.while_there_are_unsaved_changes"),
            file="app",
            path=("saving", "recovery_interval_seconds"),
        ):
            self._select(
                {
                    s: tx("settings.every_seconds", n=s)
                    if s < 60
                    else tx("settings.every_minutes", n=s // 60)
                    for s in sorted({15, 30, 60, 120, 300, saving.recovery_interval_seconds})
                },
                saving.recovery_interval_seconds,
                lambda e: self._set("app", ("saving", "recovery_interval_seconds"), e.value),
            )

    def _editor(self) -> None:
        preview = self.settings.get("editor").preview
        with self._row(
            tx("settings.preview_when_a_window_opens"), file="editor", path=("preview", "panel")
        ):
            self._select(
                {
                    "normal": tx("settings.beside_the_text"),
                    "minimized": tx("settings.minimized_to_a_strip"),
                    "expanded": tx("settings.expanded"),
                },
                preview.panel,
                lambda e: self._set("editor", ("preview", "panel"), e.value),
            )

    def _ai(self) -> None:
        ai = self.settings.get("ai")
        chosen = BY_KEY[self.ai.provider_key]
        with self._row(
            tx("settings.provider"),
            tx("settings.where_the_ai_runs_a"),
            file="ai",
            path=("provider",),
        ):
            self._grey_later(
                self._select(
                    {p.key: self._provider_label(p) for p in CATALOG},
                    chosen.key,
                    lambda e: self._choose_provider(e.value),
                )
            )
        self._model_rows(chosen)
        with self._row(
            tx("settings.wait_for_an_answer"),
            tx("settings.how_long_an_ai_action"),
            file="ai",
            path=("timeout_seconds",),
        ):
            self._select(
                {s: f"{s // 60} min" if s >= 60 else f"{s} s" for s in [60, 120, 300, 600, 1200]}
                | {ai.timeout_seconds: f"{ai.timeout_seconds} s"},
                ai.timeout_seconds,
                lambda e: self._set("ai", ("timeout_seconds",), e.value),
            )
        with self._row(
            tx("settings.text_the_model_reads_at"),
            tx("settings.in_tokens_about_of_a"),
            file="ai",
            path=("context_tokens",),
            inactive=None if chosen.local else tx("settings.only_for_a_model_on"),
        ):
            self._select(
                {n: f"{n:,}" for n in sorted({*CONTEXT_SIZES, ai.context_tokens})},
                ai.context_tokens,
                lambda e: self._set("ai", ("context_tokens",), e.value),
            )
        with self._row(
            tx("settings.use_ai_to_read_templates"),
            tx("settings.when_a_template_is_made"),
            file="app",
            path=("templates", "ai_read"),
        ):
            ui.switch(
                value=bool(self.settings.get("app").templates.ai_read),
                on_change=lambda e: self._set_ai_read(e.value),
            )
        thinks_set = chosen.local or getattr(self.ai.provider, "sets_thinking", False)
        with self._row(
            tx("settings.thinking"),
            tx("settings.whether_a_model_that_can"),
            file="ai",
            path=("thinking",),
            inactive=None if thinks_set else tx("settings.not_yet_for_this_provider"),
        ):
            self._select(
                {"auto": tx("settings.auto"), "off": tx("settings.off"), "on": tx("settings.on")},
                ai.thinking,
                lambda e: self._thinking_chosen(e.value, chosen.local),
            )
            if chosen.local:
                thinks = Text("div", "").classes("sc-set-note")
                ui.timer(0.05, lambda: self._fill_thinks(thinks), once=True)
            elif thinks_set and (note := self.ai.provider.thinking_note()):
                Text("div", note).classes("sc-set-note")
        with self._row(
            tx("settings.apply_ai_edits_directly"),
            tx("settings.without_tracked_changes_to_accept"),
            file="ai",
            path=("apply_edits_directly",),
        ):
            ui.switch(
                value=ai.apply_edits_directly,
                on_change=lambda e: self._set("ai", ("apply_edits_directly",), e.value),
            )
        self._api_keys()

    async def _thinking_chosen(self, value: str, local: bool) -> None:
        """Save the Thinking setting; On for a model on this computer asks first (Phase 6
        step 6e-1: thinking took minutes an answer in the tests)."""
        if value == "on" and local and not await self._confirm_thinking():
            self.redraw()  # back to the setting kept
            return
        self._set("ai", ("thinking",), value)

    @staticmethod
    async def _confirm_thinking() -> bool:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
            Text("h2", tx("settings.use_thinking_2")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("settings.thinking_can_make_local_models"))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("settings.keep_off"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("settings.use_thinking"), lambda: dialog.submit(True), classes="pri")
        dialog.on("hide", dialog.delete)
        return bool(await dialog)

    async def _fill_thinks(self, note: Text) -> None:
        """Say whether the chosen model can think (Ollama tells); nothing if unknown."""
        provider = self.ai.provider
        if not isinstance(provider, OllamaProvider):
            return
        try:
            thinks = await provider.can_think()
        except ProviderError:
            return
        if note.is_deleted or thinks is None:
            return
        if not thinks:
            note.text = tx("settings.doesn_t_think_this_has", model=provider.model)
        elif provider.ignores_off():
            note.text = tx("settings.always_thinks_off_has_no", model=provider.model)
        else:
            note.text = tx("settings.can_think", model=provider.model)

    def _api_keys(self) -> None:
        """One row per cloud provider: its key, kept in the keychain (PLAN.md §8.1)."""
        Text("div", tx("settings.api_keys")).classes("sc-set-group")
        Text(
            "div",
            tx("settings.kept_in_this_computer_s"),
        ).classes("sc-set-help")
        secrets = self.ai.secrets
        for info in (p for p in CATALOG if not p.local):
            # A provider for the next version: shown greyed, its buttons doing nothing.
            act = (lambda f: None) if info.later else (lambda f: f)
            with self._row(info.name, info.note, inactive=info.later or None):
                key = secrets.get(info.key)
                with ui.element("div").classes("sc-api-key"):
                    if key:
                        Text("span", tx("settings.saved", key=Secrets.masked(key))).classes(
                            "sc-api-saved"
                        )
                        HtmlButton(
                            tx("common.test"),
                            act(lambda i=info: self._test_key(i)),
                            classes="tb boxed",
                        )
                        HtmlButton(
                            tx("common.remove"),
                            act(lambda i=info: self._remove_key(i)),
                            classes="tb boxed",
                        )
                    else:
                        box = (
                            ui.input(placeholder=tx("settings.paste_the_key"))
                            .props("dense outlined type=password autocomplete=off spellcheck=false")
                            .classes("grow")
                        )
                        if not info.later:
                            box.on(
                                "keydown.enter", lambda b=box, i=info: self._save_key(i, b.value)
                            )
                        HtmlButton(
                            tx("common.save"),
                            act(lambda b=box, i=info: self._save_key(i, b.value)),
                            classes="tb boxed",
                        )
                HtmlButton(
                    tx("settings.get_a_key"),
                    act(lambda i=info: open_link(i.key_page)),
                    classes="tb link",
                ).props(f'title="{q(info.key_page)}"')

    def _ollama(self) -> None:
        ollama = self.settings.get("ollama")
        host = ollama.host
        Text("div", tx("settings.this_computer")).classes("sc-set-group")
        computer = ui.element("div").classes("w-full")
        with computer:
            Text("div", tx("common.checking")).classes("sc-set-help")
        ui.timer(0.05, lambda: self._show_hardware(computer), once=True)
        Text("div", tx("settings.running_ollama")).classes("sc-set-group")
        with self._row(tx("settings.status"), tx("settings.ollama_runs_the_models_on")) as row:
            state = Text("div", tx("common.checking")).classes("sc-set-note")
        guide = ui.element("div").classes("w-full")
        ui.timer(0.05, lambda: self._show_ollama(row, state, guide), once=True)
        with self._row(
            tx("settings.address"),
            tx("settings.where_ollama_runs_another_computer"),
            file="ollama",
            path=("host",),
        ):
            box = self._input(host, lambda v: v != host and self._set("ollama", ("host",), v))
            result = Text("div", "").classes("sc-set-note")

            async def test() -> None:
                result.text = tx("settings.testing")
                try:
                    version = await self.ai.check_ollama(box.value.strip().rstrip("/"))
                    result.text = tx("settings.connected_ollama", version=version)
                except ProviderError as exc:
                    result.text = str(exc)

            HtmlButton(tx("common.test"), test, classes="tb boxed")
        with self._row(
            tx("settings.start_ollama_when_needed"),
            tx("settings.if_it_is_installed_on"),
            file="ollama",
            path=("auto_start",),
        ):
            ui.switch(
                value=ollama.auto_start,
                on_change=lambda e: self._set("ollama", ("auto_start",), e.value),
            )
        with self._row(
            tx("settings.always_leave_ollama_running"),
            tx("settings.otherwise_when_you_quit_sciribe"),
            file="ollama",
            path=("leave_running",),
        ):
            ui.switch(
                value=ollama.leave_running,
                on_change=lambda e: self._set("ollama", ("leave_running",), e.value),
            )

    def _plugins(self) -> None:
        """Each plugin: what it does, its switch, and its state with what to do
        (step 5c). The states are checked now and every few seconds while shown."""
        from sciribe.ui.panels.references_panel import plugin_action

        Text("div", tx("settings.reference_libraries")).classes("sc-set-group")
        app = self.settings.get("app")
        states: dict[str, ui.element] = {}
        for source in SOURCES.values():
            on = bool(getattr(app.plugins, source.key))
            path = ("plugins", source.key)
            with self._row(source.name, source.description, file="app", path=path) as control:
                ui.switch(value=on, on_change=lambda e, p=path: self._set("app", p, e.value))
            row = control.parent_slot.parent
            row.props(f'data-plugin="{q(source.key)}"')
            text = row.default_slot.children[0]  # title and help
            with text:
                states[source.key] = ui.element("div").classes("sc-plugin-state")

        async def check() -> None:
            for source in SOURCES.values():
                box = states[source.key]
                if box.is_deleted:
                    return
                state = await source.state()
                if box.is_deleted:
                    return
                box.clear()
                with box:
                    Text("span", state.page).classes("sc-plugin-text")
                    if state.action:
                        HtmlButton(
                            source.actions[state.action],
                            lambda s=source, a=state.action: plugin_action(s, a),
                            classes="tb link",
                        )

        ui.timer(0.05, check, once=True)
        ui.timer(4.0, check)
        if self.focus in SOURCES:
            # Opened from the plugin's status in the References tab: its row marked.
            key, self.focus = self.focus, ""
            ui.run_javascript(
                "setTimeout(() => { const row = document.querySelector("
                f"'.sc-settings-body [data-plugin=\"{key}\"]'); if (!row) return;"
                " row.scrollIntoView({block: 'nearest'}); row.classList.add('sc-set-flash');"
                " row.querySelector('.q-toggle')?.focus();"
                " setTimeout(() => row.classList.remove('sc-set-flash'), 1600); }, 150)"
            )

    def _references(self) -> None:
        Text("div", tx("settings.finding_references")).classes("sc-set-group")
        with self._row(
            tx("settings.always_used"),
            tx("settings.doi_org_crossref_and_ncbi"),
        ):
            pass
        app = self.settings.get("app")
        for key, name, help in LITERATURE:
            path = ("literature", key)
            with self._row(name, help, file="app", path=path) as control:
                ui.switch(
                    value=bool(getattr(app.literature, key)),
                    on_change=lambda e, p=path: self._set("app", p, e.value),
                )
            control.parent_slot.parent.props(f'data-source="{q(key)}"')
            if key == "openalex":
                self._openalex_key(control.parent_slot.parent)
        if self.focus in {key for key, _, _ in LITERATURE} or self.focus == "literature":
            # Opened from the References tab's line naming sources that are off.
            key, self.focus = self.focus, ""
            ui.run_javascript(
                "setTimeout(() => { const row = document.querySelector("
                f"'.sc-settings-body [data-source=\"{key}\"]') || document.querySelector("
                "'.sc-settings-body [data-source]'); if (!row) return;"
                " row.scrollIntoView({block: 'nearest'}); row.classList.add('sc-set-flash');"
                " (row.querySelector('.sc-openalex input:not([type=checkbox])')"
                " || row.querySelector('.sc-openalex-stop .q-toggle')"
                " || row.querySelector('.q-toggle'))"
                "?.focus();"
                " setTimeout(() => row.classList.remove('sc-set-flash'), 1600); }, 150)"
            )

    # The user's free OpenAlex key (PLAN.md §12.1.90, step 8c-2c): kept in the keychain,
    # sent only to OpenAlex; without it OpenAlex isn't asked, and the citing actions open
    # this row.
    OPENALEX = "openalex"

    def _openalex_key(self, row: ui.element) -> None:
        key = self.ai.secrets.get(self.OPENALEX) or ""
        changing = bool(key) and getattr(self, "changing_openalex", False)
        with row, ui.element("div").classes("sc-openalex"):
            if key and not changing:
                with ui.element("div").classes("sc-api-key"):
                    Text("span", tx("settings.key_saved", key=Secrets.masked(key))).classes(
                        "sc-api-saved"
                    )
                    HtmlButton(tx("common.change"), self._change_openalex, classes="tb boxed")
                    HtmlButton(tx("common.remove"), self._remove_openalex, classes="tb boxed")
                left = Text("div", self._openalex_left()).classes("sc-set-note sc-openalex-left")
                if literature.ALLOWANCE.searches() is None:
                    background_tasks.create(self._refresh_openalex_left(key, left))
                path = ("literature", "stop_when_used_up")
                with ui.element("div").classes("sc-openalex-stop"):
                    ui.switch(
                        literature.STOP_SETTING,
                        value=bool(self.settings.get("app").literature.stop_when_used_up),
                        on_change=lambda e, p=path: self._set("app", p, e.value),
                    )
                    Text(
                        "div",
                        tx("settings.find_citations_refine_cite_and"),
                    ).classes("sc-set-help")
                return
            if not key:
                Text("div", tx("settings.free_key_needed_for_find")).classes(
                    "sc-set-note sc-openalex-need"
                )
            with ui.element("ol").classes("sc-guide-steps"):
                with ui.element("li"):
                    Text("span", tx("settings.create_a_free_openalex_account"))
                    HtmlButton(
                        tx("settings.open_openalex"),
                        lambda: open_link(literature.OPENALEX_KEY_PAGE),
                        classes="tb link",
                    ).props(f'title="{q(literature.OPENALEX_KEY_PAGE)}"')
                with ui.element("li"):
                    Text("span", tx("settings.copy_your_api_key"))
                with ui.element("li"):
                    Text("span", tx("settings.paste_it_here_and_choose"))
                    with ui.element("div").classes("sc-api-key"):
                        box = (
                            ui.input(placeholder=tx("settings.paste_the_key"))
                            .props("dense outlined type=password autocomplete=off spellcheck=false")
                            .classes("grow")
                        )
                        held: list[HtmlButton] = []
                        save = HtmlButton(
                            tx("common.save"),
                            lambda: self._save_openalex(box, held[0]),
                            classes="tb boxed",
                        )
                        held.append(save)
                        box.on("keydown.enter", lambda: self._save_openalex(box, save))
                        if changing:  # the saved key stays until a new one is accepted
                            HtmlButton(tx("common.cancel"), self._keep_openalex, classes="tb boxed")
            Text(
                "div",
                tx("settings.kept_in_this_computer_s_2"),
            ).classes("sc-set-help")

    @staticmethod
    def _openalex_left() -> str:
        seen = literature.ALLOWANCE.searches()
        if seen is None:
            return tx("settings.checking_searches")
        left, per_day = seen
        if left <= 0:
            return literature.openalex_limit_text()
        return tx("settings.searches_left", per_day=f"{per_day:,}", left=f"{left:,}")

    async def _refresh_openalex_left(self, key: str, label: Text) -> None:
        """The searches left today, from one free request with the saved key."""
        state = await literature.check_openalex_key(key)
        if label.is_deleted:
            return
        if state == "refused":
            label.set_text(tx("settings.openalex_no_longer_accepts_this"))
        elif state in ("ok", "used up"):
            label.set_text(self._openalex_left())
        else:
            label.set_text(tx("settings.today_s_searches_can_t"))

    async def _save_openalex(self, box: ui.input, button: HtmlButton) -> None:
        value = (box.value or "").strip()
        if not value:
            ui.notify(tx("settings.paste_the_key_first"))
            return
        button.set_text(tx("common.checking"))  # greyed until OpenAlex answers
        button.props("disabled")
        try:
            state = await literature.check_openalex_key(value)
        finally:
            if not button.is_deleted:
                button.set_text(tx("common.save"))
                button.props(remove="disabled")
        if state == "refused":
            ui.notify(
                tx("settings.openalex_didn_t_accept_this"),
                type="warning",
            )
            return
        if state not in ("ok", "used up"):  # used up: the key is accepted all the same
            ui.notify(
                tx("settings.openalex_can_t_be_reached"),
                type="warning",
                multi_line=True,
            )
            return
        try:
            self.ai.secrets.set(self.OPENALEX, value)
        except SecretsError as exc:
            literature.set_openalex_key(self.ai.secrets.get(self.OPENALEX) or "")
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        self.changing_openalex = False
        ui.notify(tx("settings.the_openalex_key_is_saved"))  # before the row is redrawn
        self._openalex_changed()

    def _change_openalex(self) -> None:
        """Change: the guide again; the saved key is kept until a new one is accepted."""
        self.changing_openalex = True
        self.focus = self.OPENALEX
        self.redraw()

    def _keep_openalex(self) -> None:
        self.changing_openalex = False
        self.redraw()

    async def _remove_openalex(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:440px"):
            Text("h2", tx("settings.remove_the_openalex_key")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("settings.it_is_deleted_from_this"))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("common.remove"), lambda: dialog.submit(True), classes="pri")
        dialog.on("hide", dialog.delete)
        if not await dialog:
            return
        try:
            self.ai.secrets.delete(self.OPENALEX)
        except SecretsError as exc:
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        literature.set_openalex_key("")
        self._openalex_changed()

    def _openalex_changed(self) -> None:
        """The windows follow: the citing actions, the References tab's line."""
        self.settings.bus.publish("settings.changed", file="app", path=("literature", "key"))
        self.focus = self.OPENALEX
        self.redraw()

    def _shortcuts(self) -> None:
        mod = "⌘" if MAC else tx("keys.ctrl")
        Text(
            "div",
            tx("settings.shortcuts_help")
            + " "
            + (tx("settings.shortcuts_mac") if MAC else tx("settings.shortcuts_other")),
        ).classes("sc-set-help")
        if self.settings.shortcuts_changed():
            with ui.row().classes("w-full justify-end"):
                HtmlButton(
                    tx("settings.reset_all_shortcuts"), self._reset_all_keys, classes="tb link"
                )
        keys = self.settings.shortcuts()
        for group in shortcuts.GROUPS:
            Text("h4", tx(f"menu.{group.lower()}.title")).classes("sc-set-group")
            for action in (a for a in shortcuts.ACTIONS if a.group == group):
                if action.scope == "system":
                    with self._row(action.label, tx("settings.kept_as_the_system_has")):
                        Text("kbd", key_text(action.keys)).classes("sc-key sc-key-system")
                    continue
                path = ("keys", action.id)
                soon = tx("settings.arrives_in", phase=action.phase) if action.phase else None
                if action.phase == "Later":
                    soon = tx("settings.arrives_later")
                with self._row(
                    action.label,
                    file="keybindings",
                    path=path,
                    soon=soon,
                    on_reset=lambda a=action: self._reset_key(a.id),
                ) as control:
                    recording = self.recording == action.id
                    text = (
                        tx("settings.press_keys")
                        if recording
                        else key_text(keys[action.id]) or tx("settings.no_shortcut")
                    )
                    chip = HtmlButton(text, lambda a=action: self._record(a.id))
                    chip.classes("sc-key" + (" recording" if recording else ""))
                    aria = tx("settings.key_aria", action=action.label, keys=text)
                    chip.props(f'aria-label="{q(aria)}"')
                    if self.key_message and self.key_message[0] == action.id:
                        with control:
                            Text("div", self.key_message[1]).classes("sc-set-note error")
        Text("div", tx("settings.every_shortcut_needs_except_the", mod=mod)).classes("sc-set-help")

    def _record(self, action_id: str) -> None:
        self.recording = action_id
        self.key_message = None
        self.redraw()
        self.recorder.record()

    async def _recorded(self, keys: str | None) -> None:
        action_id, self.recording = self.recording, None
        if action_id is None or keys is None:  # Esc
            self.redraw()
            return
        text = "" if keys == "Backspace" else keys
        await self._change_key(action_id, text)

    async def _reset_key(self, action_id: str) -> None:
        self.key_message = None
        await self._change_key(
            action_id, self.settings.store.default("keybindings", ("keys", action_id))
        )

    async def _reset_all_keys(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:460px"):
            Text("h2", tx("settings.reset_all_shortcuts_2")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("settings.every_shortcut_goes_back_to"))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("settings.reset_all"), lambda: dialog.submit(True), classes="pri")
        dialog.on("hide", dialog.delete)
        if not await dialog:
            return
        self.recording, self.key_message = None, None
        self.settings.reset_shortcuts()
        self.redraw()

    async def _change_key(self, action_id: str, text: str) -> None:
        reason = shortcuts.problem(text) if text else None
        if reason:
            self.key_message = (action_id, f"{key_text(text) or text}: {reason}")
            self.redraw()
            return
        current = self.settings.shortcuts()
        other = shortcuts.clash(current, action_id, text) if text else None
        if other and not await self._ask_swap(action_id, other, text, current[action_id]):
            self.redraw()
            return
        try:
            self.settings.set_shortcut(action_id, text, swap=True)
        except ValueError as exc:
            self.key_message = (action_id, str(exc))
        self.redraw()

    async def _ask_swap(self, action_id: str, other: str, text: str, old: str) -> bool:
        label, other_label = shortcuts.BY_ID[action_id].label, shortcuts.BY_ID[other].label
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:460px"):
            Text(
                "h2", tx("settings.is_used_for", text=key_text(text), other_label=other_label)
            ).style("margin:0;font-size:18px;font-weight:600")
            if old:
                ui.label(
                    tx("settings.swap_them_then_gets", other_label=other_label, old=key_text(old))
                )
            else:
                ui.label(tx("settings.use_it_for_then_has", label=label, other_label=other_label))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(
                    tx("settings.swap") if old else tx("settings.use_it"),
                    lambda: dialog.submit(True),
                    classes="pri",
                )
        answer = await dialog
        dialog.delete()
        return bool(answer)

    def _privacy(self) -> None:
        host = self.settings.get("ollama").host
        local = host.startswith(("http://127.0.0.1", "http://localhost"))
        with ui.element("div").classes("sc-set-prose"):
            Text("p", tx("settings.no_usage_data_is_sent"))
            if local:
                Text("p", tx("settings.ai_requests_go_to_ollama"))
            else:
                Text("p", tx("settings.ai_requests_go_to_ollama_2", host=host))
            Text("p", tx("settings.api_keys_for_cloud_models"))
        with self._row(tx("settings.privacy_notice")):
            HtmlButton(tx("settings.read"), show_privacy, classes="tb boxed")
        with self._row(tx("settings.settings_files"), str(config_dir())):
            HtmlButton(REVEAL_LABEL, lambda: self._reveal_config(), classes="tb boxed")
        with self._row(
            tx("settings.anonymous_statistics"),
            tx("settings.which_features_you_use_never"),
            file="app",
            path=("privacy", "statistics"),
        ):
            with ui.row().classes("items-center gap-3 no-wrap"):
                HtmlButton(
                    tx("settings.show_what_is_sent"), self._show_statistics, classes="tb link"
                )
                ui.switch(
                    value=self.settings.get("app").privacy.statistics,
                    on_change=lambda e: self._set("app", ("privacy", "statistics"), e.value),
                )
        record = SupportRecord()
        days = record.writing_days()
        with self._row(
            tx("settings.writing_days"),
            tx("settings.kept_on_this_computer_for", days=days),
        ):
            HtmlButton(tx("common.clear"), lambda: self._clear_support(record), classes="tb boxed")

    @staticmethod
    def _show_statistics() -> None:
        report = json.dumps(STATS.report(), indent=2)
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:460px"):
            Text("h2", tx("settings.what_is_sent")).style("margin:0;font-size:18px;font-weight:600")
            ui.label(tx("settings.at_most_once_a_day")).classes("text-sm")
            Text("pre", report).style(
                "max-height:320px;overflow:auto;font-size:12px;background:#f6f6f8;"
                "padding:10px;border-radius:6px;margin:0;width:100%"
            )
            with ui.row().classes("w-full justify-end"):
                HtmlButton(tx("common.close"), dialog.close, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def _clear_support(self, record: SupportRecord) -> None:
        record.clear()
        self.redraw()

    @staticmethod
    def _reveal_config() -> None:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        reveal(folder)
