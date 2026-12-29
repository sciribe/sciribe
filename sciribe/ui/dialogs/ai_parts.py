"""Controls shared by Settings and the AI setup guide (PLAN.md §8.2): the rows,
choosing the provider and model, API keys, model tests, downloads, the hardware check
and Ollama's state. One copy of each, so the two always agree."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from nicegui import ui

from sciribe.core.ai.hardware import CAVEAT, verdict
from sciribe.core.ai.providers import PROVIDERS, ProviderError
from sciribe.core.ai.providers.catalog import BY_KEY, LATER
from sciribe.core.text import tx
from sciribe.services.ai import AIService
from sciribe.services.hardware import measure
from sciribe.services.secrets import SecretsError
from sciribe.services.settings import SettingsService
from sciribe.services.system import open_link
from sciribe.ui.safe import q
from sciribe.ui.shell.keys import key_text
from sciribe.ui.theme import HtmlButton, Text

MAC = sys.platform == "darwin"
WINDOWS = sys.platform.startswith("win")


async def confirm_download(name: str, size_gb: float | None) -> bool:
    """Ask before downloading a model chosen in a model list (step 6e-3)."""
    size = f"about {size_gb:g} GB" if size_gb else tx("ai_parts.its_size_depends_on_the")
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
        Text("h2", tx("ai_parts.download_2", name=name)).style(
            "margin:0;font-size:18px;font-weight:600"
        )
        ui.label(tx("ai_parts.it_comes_from_the_ollama", size=size))
        with ui.row().classes("w-full justify-end gap-2"):
            HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
            HtmlButton(tx("ai_parts.download"), lambda: dialog.submit(True), classes="pri")
    dialog.on("hide", dialog.delete)
    return bool(await dialog)


class AIParts:
    """A page that shows these controls sets `settings` and `ai`, and redraws itself
    with `redraw` after a change."""

    settings: SettingsService
    ai: AIService

    def redraw(self) -> None:
        raise NotImplementedError

    def _offline(self) -> bool:
        return bool(self.ai.connection and self.ai.connection.offline)

    def _phase_note(self) -> str | None:
        """Why the shown page's settings are greyed (a later phase), if they are."""
        return None

    def _set(self, file: str, path: tuple, value: Any, *, redraw: bool = True) -> None:
        try:
            self.settings.set(file, path, value)
        except ValueError as exc:
            ui.notify(tx("ai_parts.not_changed", exc=exc), type="warning")
        if redraw:
            self.redraw()

    @contextmanager
    def _row(
        self,
        title: str,
        help: str = "",
        *,
        file: str | None = None,
        path: tuple = (),
        soon: str | None = None,
        inactive: str | None = None,
        on_reset: Callable[[], Any] | None = None,
    ) -> Iterator[ui.element]:
        """One setting: its title and help on the left, its control on the right.
        `soon`: arrives in a later phase. `inactive`: why it does not apply now."""
        soon = soon or inactive or self._phase_note()
        env = self.settings.env_var(file, path) if file else None
        with ui.element("div").classes("sc-set-row" + (" later" if soon else "")):
            with ui.element("div").classes("sc-set-text"):
                Text("div", title).classes("sc-set-title")
                if help:
                    Text("div", help).classes("sc-set-help")
                if env:
                    Text("div", tx("ai_parts.set_by_for_this_session", env=env)).classes(
                        "sc-set-note"
                    )
                if inactive:
                    Text("div", inactive).classes("sc-set-help")
            with ui.element("div").classes("sc-set-control") as control:
                yield control
                if file and not env and not soon and not self.settings.is_default(file, path):
                    default = self.settings.store.default(file, path)
                    shown = key_text(default) if file == "keybindings" else default
                    HtmlButton(
                        tx("ai_parts.reset"),
                        on_reset or (lambda: self._set(file, path, default)),
                        classes="tb link",
                        tooltip=tx(
                            "ai_parts.back_to_the_default", empty=shown if shown != "" else "empty"
                        ),
                    )
        if env or soon:
            for element in control.descendants():
                if isinstance(element, HtmlButton):
                    element.classes("soon").props('aria-disabled="true"')
                elif element is not control:
                    element.props("disable")

    @staticmethod
    def _select(options: dict | list, value: Any, on_change=None, **kw) -> ui.select:
        return (
            ui.select(options, value=value, on_change=on_change, **kw)
            .props("dense outlined options-dense")
            .classes("sc-set-input")
        )

    @staticmethod
    def _input(value: str, on_commit, placeholder: str = "") -> ui.input:
        """A text box that saves when the user presses Enter or leaves it."""
        box = (
            ui.input(value=value, placeholder=placeholder)
            .props("dense outlined")
            .classes("sc-set-input")
        )
        box.on("blur", lambda: on_commit(box.value))
        box.on("keydown.enter", lambda: on_commit(box.value))
        return box

    def _model_rows(self, chosen) -> None:
        """The model list with ratings, Test this model and, for Ollama, downloads."""
        with self._row(
            tx("ai_parts.model"),
            tx("ai_parts.the_model_used_for_ai", name=chosen.name),
            file="ai",
            path=("model",),
        ):
            model = self._select(
                [self.ai.model],
                self.ai.model,
                lambda e: e.value and self._model_chosen(e.value, e.sender),
                new_value_mode="add-unique",
            ).props("use-input hide-selected fill-input input-debounce=0")
            status = Text("div", tx("ai_parts.looking_for_installed_models")).classes("sc-set-note")
            self._get_it = ui.element("div")  # Download it, for a chosen model not installed
            # Models Sciribe hasn't tested, folded away (Phase 6 step 6e-3).
            ui.switch(
                tx("ai_parts.show_models_not_verified"),
                value=getattr(self, "_unverified", False),
                on_change=lambda e: self._show_unverified(model, e.value),
            ).props("dense").classes("sc-set-note")
            if self.ai.models:
                tested = Text("div", self._tested_text()).classes("sc-set-note")
                HtmlButton(
                    tx("ai_parts.test_this_model"),
                    lambda: self._test_model(tested),
                    classes="tb boxed",
                ).props(f'title="{q(tx("ai_parts.about_30_seconds_speed_following"))}"')
        downloads = ui.element("div").classes("w-full") if chosen.local else None
        if not self.settings.env_var("ai", ("model",)):
            ui.timer(0.05, lambda: self._fill_models(model, status, downloads), once=True)

    @staticmethod
    def _provider_label(p) -> str:
        return (
            f"{p.name} · {tx('ai_parts.on_this_computer') if p.local else tx('ai_parts.cloud')}"
            + (LATER if p.later else "")
        )

    @staticmethod
    def _grey_later(select: ui.select) -> ui.select:
        """Providers not offered yet stay in the list, greyed (PLAN.md §8.1)."""
        return select.props(f":option-disable=\"o => String(o.label).endsWith('{LATER}')\"")

    def _choose_provider(self, key: str) -> None:
        info = BY_KEY[key]
        if info.later:
            ui.notify(f"{info.name}: {info.later}")
            self.redraw()
            return
        if not info.local and not self.ai.secrets.has(key):
            ui.notify(tx("ai_parts.save_an_api_key_for", name=info.name))
            self.redraw()
            return
        self.ai.choose_provider(key)
        self.redraw()

    async def _test_key(self, info) -> None:
        """Ask the provider for its models with the saved key (PLAN.md §8.2)."""
        provider = PROVIDERS.get(info.key)(api_key=self.ai.secrets.get(info.key) or "")
        note = ui.notification(tx("ai_parts.testing", name=info.name), spinner=True, timeout=None)
        try:
            models = await provider.list_models()
        except ProviderError as exc:
            note.dismiss()
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        note.dismiss()
        ui.notify(
            tx("ai_parts.connected_to_models_available", company=info.company, models=len(models))
        )

    def _save_key(self, info, value: str) -> None:
        try:
            self.ai.secrets.set(info.key, value or "")
        except SecretsError as exc:
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        self.ai.key_changed(info.key)
        ui.notify(tx("ai_parts.the_key_is_saved_in", name=info.name))
        self.redraw()

    async def _remove_key(self, info) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:440px"):
            Text("h2", tx("ai_parts.remove_the_key", name=info.name)).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("ai_parts.it_is_deleted_from_this", company=info.company))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("common.remove"), lambda: dialog.submit(True), classes="pri")
        dialog.on("hide", dialog.delete)
        if not await dialog:
            return
        try:
            self.ai.secrets.delete(info.key)
        except SecretsError as exc:
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        self.ai.key_changed(info.key)
        self.redraw()

    @staticmethod
    def _rating_slot(select: ui.select, ranking) -> None:
        """Each model in the list with its rating on the right, in the rating's colour
        (the same as the toolbar's model menu)."""
        ratings = {
            a.name: [tx("ai_parts.too_large"), "large"] if a.too_large else [a.label, a.tier_class]
            for a in ranking.shown
        }
        table = json.dumps(ratings).replace("'", "\\u0027")
        pick = f'({table})[props.opt.label] || ["", "none"]'  # options are numbered
        select.add_slot(
            "option",
            '<q-item v-bind="props.itemProps">'
            "<q-item-section>{{ props.opt.label }}</q-item-section>"
            "<q-item-section side>"
            f"<span :class='\"sc-rating sc-tier-\" + ({pick})[1]'>{{{{ ({pick})[0] }}}}</span>"
            "</q-item-section></q-item>",
        )
        select.update()

    def _model_options(self, select: ui.select) -> None:
        """The tested models that fit, and with the switch on every other one (6e-3)."""
        ranking = getattr(self, "_ranking", None)
        if ranking is None or select.is_deleted:
            return
        shown = ranking.shown if getattr(self, "_unverified", False) else ranking.top
        models = [a.name for a in shown]
        current = self.ai.model
        select.set_options(models if current in models else [*models, current], value=current)
        self._rating_slot(select, ranking)

    def _show_unverified(self, select: ui.select, on: bool) -> None:
        self._unverified = on
        self._model_options(select)

    async def _fill_models(self, select: ui.select, status: Text, downloads=None) -> None:
        manager = self.ai.ollama
        starting = False
        if self.ai.provider.local and manager and self.settings.get("ollama").auto_start:
            starting = (await manager.status()).state == "stopped"
            if starting:
                status.text = tx("ai_parts.starting_ollama")
        try:
            ranking = await self.ai.ranked_models()
        except ProviderError as exc:
            if not status.is_deleted:
                status.text = tx("ai_parts.type_the_model_s_name", exc=exc)
            return
        if select.is_deleted:  # the dialog was closed meanwhile
            return
        current = self.ai.model
        self._ranking = ranking
        self._model_options(select)
        models = [a.name for a in ranking.shown if a.download_gb is None]  # installed
        local = self.ai.provider.local
        self._downloads_box, self._installed = downloads, models
        if downloads is not None and self.ai.models:
            self._hw = await asyncio.to_thread(measure)
            if not downloads.is_deleted:
                self._show_downloads(downloads, models)
        missing = next((a for a in ranking.shown if a.name == current and a.download_gb), None)
        if missing and not self._get_it.is_deleted:
            status.text = tx("ai_parts.is_not_installed_yet", current=current)
            with self._get_it:
                HtmlButton(
                    tx("ai_parts.download_it"),
                    lambda: self._download_and_use(current, missing.download_gb),
                    classes="tb boxed",
                )
        elif current not in models:
            status.text = (
                tx("ai_parts.is_not_installed_download_it", current=current)
                if local
                else tx("ai_parts.is_not_offered_with_this", current=current)
            )
        else:
            where = "installed" if local else "available"
            note = ranking.note(local)
            status.text = f"{len(models)} {where}" + (
                f"; {note[:1].lower()}{note[1:]}." if note else "."
            )
        status.text += tx("ai_parts.not_listed_type_its_name")
        if starting:
            ui.notify(tx("ai_parts.sciribe_started_ollama_it_stops"))

    # ------------------------------------------------------------ model tests
    def _tested_text(self) -> str:
        result = self.ai.models.result(self.ai.model) if self.ai.models else None
        return tx("ai_parts.tested", date=result.date, summary=result.summary) if result else ""

    async def _test_model(self, note: Text) -> None:
        note.text = tx("ai_parts.testing_about_30_seconds")
        try:
            await self.ai.models.test()
        except ProviderError as exc:
            if not note.is_deleted:
                note.text = str(exc)
            return
        if not note.is_deleted:
            note.text = self._tested_text()

    # ------------------------------------------------------------ downloads
    async def _model_chosen(self, name: str, select: ui.select) -> None:
        """A model chosen in the list: used; a tested local model not installed yet is
        downloaded first, after asking, and used when done (step 6e-3)."""
        if name == self.ai.model:
            return  # also the list set back below
        ranking = getattr(self, "_ranking", None)
        missing = next(
            (a for a in (ranking.shown if ranking else []) if a.name == name and a.download_gb),
            None,
        )
        if missing is None:
            self._set("ai", ("model",), name)
            return
        select.value = self.ai.model  # the model in use stays until the download is done
        await self._download_and_use(name, missing.download_gb)

    async def _download_and_use(self, name: str, size_gb: float | None) -> None:
        tools = self.ai.models
        if tools is None:
            return
        problem = tools.disk_problem(size_gb) if size_gb else ""
        if problem:
            ui.notify(problem, type="warning")
            return
        if not await confirm_download(name, size_gb):
            return
        tools.download(name, use=True)
        box = getattr(self, "_downloads_box", None)
        if box is not None and not box.is_deleted:
            self._show_downloads(box, getattr(self, "_installed", []), name)

    def _show_downloads(self, box: ui.element, installed: list[str], name: str = "") -> None:
        """Downloads into Ollama: any model by name, and those under way with their
        progress (PLAN.md §8.4). A model chosen in the list above starts here, its name
        filled in (step 6e-3). Downloads go on when Settings is closed."""
        tools = self.ai.models
        hw = getattr(self, "_hw", None) or measure()
        fits = verdict(hw)
        under_way = [n for n in tools.downloads if n not in installed]
        box.clear()
        with box:
            Text("div", tx("ai_parts.download_a_model")).classes("sc-set-group")
            if self._offline():
                Text("div", tx("ai_parts.you_are_offline_downloading_a")).classes(
                    "sc-hw-verdict below"
                )
            if not fits.local_ok:
                Text("div", fits.text).classes("sc-hw-verdict below")
            with self._row(
                tx("ai_parts.another_model"),
                tx("ai_parts.choose_a_tested_model_in"),
            ):
                with ui.element("div").classes("sc-api-key"):
                    other = (
                        ui.input(value=name, placeholder=tx("ai_parts.for_example_llama3_2_3b"))
                        .props("dense outlined spellcheck=false")
                        .classes("grow")
                    )

                    def start_other() -> None:
                        if (other.value or "").strip():
                            tools.download(other.value)
                            self._show_downloads(box, installed, other.value.strip())

                    other.on("keydown.enter", start_other)
                    HtmlButton(tx("ai_parts.download"), start_other, classes="tb boxed")
                HtmlButton(
                    tx("ai_parts.browse_models"),
                    lambda: open_link("https://ollama.com/library"),
                    classes="tb link",
                )
            for n in under_way:
                self._download_row(n, "", None)

    def _download_row(self, name: str, help: str, size_gb: float | None) -> None:
        with self._row(name, help):
            area = ui.element("div").classes("sc-download")
        self._draw_download(area, name, size_gb)

    def _draw_download(self, area: ui.element, name: str, size_gb: float | None) -> None:
        if area.is_deleted:
            return
        tools = self.ai.models
        job = tools.downloads.get(name)
        area.clear()
        with area:
            if job and job.running:
                ui.linear_progress(value=job.fraction, show_value=False).props(
                    "rounded size=8px color=primary"
                ).classes("sc-download-bar")
                done = (
                    f"{job.done / 1024**3:.1f} of {job.total / 1024**3:.1f} GB"
                    if job.total
                    else tx("ai_parts.starting")
                )
                Text("span", f"{job.fraction:.0%} · {done}" if job.total else done).classes(
                    "sc-set-note"
                )
                HtmlButton(tx("common.cancel"), lambda: tools.cancel(name), classes="tb link")
                ui.timer(0.5, lambda: self._draw_download(area, name, size_gb), once=True)
            elif job and job.finished:
                Text("span", tx("ai_parts.downloaded")).classes("sc-api-saved")
                if not job.listed:
                    job.listed = True  # once: the new model joins the list above
                    ui.timer(0.3, self.redraw, once=True)
            else:
                if job and job.error:
                    Text("span", job.error).classes("sc-set-note error")

                def start() -> None:
                    problem = tools.disk_problem(size_gb) if size_gb else ""
                    if problem:
                        ui.notify(problem, type="warning")
                        return
                    tools.download(name, use=bool(job and job.use))
                    self._draw_download(area, name, size_gb)

                HtmlButton(
                    tx("common.retry") if job else tx("ai_parts.download"),
                    start,
                    classes="tb boxed",
                )

    async def _show_hardware(self, box: ui.element):
        """What this computer can run, said honestly (PLAN.md §8.2)."""
        hw = await asyncio.to_thread(measure)
        if box.is_deleted:
            return None
        result = verdict(hw)
        box.clear()
        with box:
            for label, value in hw.lines():
                with self._row(label):
                    Text("div", value).classes("sc-set-note")
            Text("div", result.text).classes(f"sc-hw-verdict {result.level}")
            Text("div", CAVEAT).classes("sc-set-help")
        return result

    async def _show_ollama(self, row, state: Text, guide) -> None:
        """Ollama's state, what can be done about it, and the install guide; while it is
        missing, checked again every few seconds (PLAN.md §8.3)."""
        manager = self.ai.ollama
        if manager is None:
            state.text = tx("ai_parts.not_available")
            return
        status = await manager.status()
        if state.is_deleted:
            return
        control = row  # the row's control area
        for child in list(control):
            if isinstance(child, HtmlButton):
                child.delete()
        guide.clear()
        if status.state == "running":
            whose = tx("ai_parts.sciribe_started_it_and_stops") if status.ours else ""
            state.text = tx("ai_parts.running_ollama", version=status.version, whose=whose)
        elif status.state == "stopped":
            state.text = tx("ai_parts.installed_not_running")
            with control:
                HtmlButton(
                    tx("ai_parts.start"),
                    lambda: self._start_ollama(row, state, guide),
                    classes="tb boxed",
                )
        elif status.state == "remote":
            state.text = status.message
        else:
            state.text = tx("ai_parts.not_installed_on_this_computer")
            with guide:
                self._install_guide()
            ui.timer(4, lambda: self._show_ollama(row, state, guide), once=True)

    async def _start_ollama(self, row, state: Text, guide) -> None:
        state.text = tx("ai_parts.starting")
        started = await self.ai.ollama.start()
        if not started and not state.is_deleted:
            ui.notify(tx("ai_parts.ollama_did_not_start_its"))
        if not state.is_deleted:
            await self._show_ollama(row, state, guide)

    def _install_guide(self) -> None:
        """How to install Ollama on this operating system (PLAN.md §8.3). Sciribe checks
        again by itself every few seconds."""
        with ui.element("div").classes("sc-install"):
            Text("div", tx("ai_parts.install_ollama")).classes("sc-install-title")
            if MAC:
                steps = [
                    tx("ai_parts.download_ollama_for_macos_and"),
                    tx("ai_parts.drag_ollama_to_applications_then"),
                ]
                link = "https://ollama.com/download/mac"
                alternative = tx("ai_parts.with_homebrew_instead_brew_install")
            elif WINDOWS:
                steps = [
                    tx("ai_parts.download_the_ollama_installer_for"),
                ]
                link = "https://ollama.com/download/windows"
                alternative = ""
            else:
                steps = [
                    tx("ai_parts.open_a_terminal_and_run"),
                ]
                link = "https://ollama.com/download/linux"
                alternative = ""
            with ui.element("ol"):
                for step in steps:
                    Text("li", step)
            if not MAC and not WINDOWS:
                command = "curl -fsSL https://ollama.com/install.sh | sh"
                with ui.element("div").classes("sc-install-command"):
                    Text("code", command)
                    HtmlButton(tx("ai_parts.copy"), classes="tb boxed").on(
                        "click", js_handler=f"() => navigator.clipboard.writeText({command!r})"
                    )
            with ui.element("div").classes("sc-install-actions"):
                if MAC or WINDOWS:
                    HtmlButton(
                        tx("ai_parts.download_ollama"), lambda: open_link(link), classes="pri"
                    )
                else:
                    HtmlButton(
                        tx("ai_parts.ollama_for_linux"), lambda: open_link(link), classes="tb link"
                    )
            if alternative:
                Text("div", alternative).classes("sc-set-help")
