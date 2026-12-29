"""The AI setup guide (PLAN.md §8.2). Opens at the first start, before the editor is
used; afterwards by itself only when an AI action finds AI not ready, at the page that
fixes it, also from AI → Change model. Each path skips what is already done. The controls
are those of Settings (AIParts), so the two always agree."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

from sciribe.core.ai.providers import PROVIDERS, KeyRefused, ProviderError
from sciribe.core.ai.providers.catalog import BY_KEY, CATALOG, LATER
from sciribe.core.text import tx
from sciribe.services.ai import AIService
from sciribe.services.hints import Hints
from sciribe.services.secrets import Secrets, SecretsError
from sciribe.services.settings import SettingsService
from sciribe.services.system import open_link
from sciribe.ui.dialogs.ai_parts import AIParts
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon

HINT = "ai_setup"  # in state/hints.json: stopped once set up or put off

TITLES = {
    "choose": tx("ai_setup.set_up_ai_in_the"),
    "local": tx("ai_setup.ai_on_this_computer"),
    "cloud": tx("ai_setup.ai_in_the_cloud"),
    "done": tx("ai_setup.ai_is_set_up"),
}

COMPARISON = [
    ("", tx("ai_setup.cloud"), tx("ai_setup.on_this_computer_ollama")),
    (
        tx("ai_setup.quality"),
        tx("ai_setup.the_best_models"),
        tx("ai_setup.lower_depends_on_this_computer"),
    ),
    (tx("ai_setup.speed"), tx("ai_setup.fast"), tx("ai_setup.slower_especially_on_a_laptop")),
    (
        tx("ai_setup.privacy"),
        tx("ai_setup.your_text_is_sent_to"),
        tx("ai_setup.your_text_stays_on_this"),
    ),
    (tx("ai_setup.cost"), tx("ai_setup.you_pay_the_provider_per"), tx("ai_setup.free")),
    (tx("ai_setup.internet"), tx("ai_setup.needed"), tx("ai_setup.not_needed_for_writing_help")),
    (
        tx("ai_setup.setup"),
        tx("ai_setup.an_account_credit_and_an"),
        tx("ai_setup.install_ollama_download_a_model"),
    ),
]

INTERNET_NOTE = tx("ai_setup.sciribe_works_best_online_citations")
POLICY_NOTE = tx("ai_setup.for_unpublished_or_sensitive_research")
VERIFIED_NOTE = tx("ai_setup.citations_are_always_checked_against")
DISCLAIMER = tx("ai_setup.ai_can_be_wrong_check")


class AISetupGuide(AIParts):
    open_now = False  # one guide at a time, whichever window asked

    def __init__(
        self,
        settings: SettingsService,
        ai: AIService,
        hints: Hints,
        *,
        page: str = "choose",
        reason: str = "",
        first: bool = False,
        on_close: Callable[[], object] | None = None,
    ) -> None:
        self.settings = settings
        self.ai = ai
        self.hints = hints
        self.first = first
        self.on_close = on_close
        self.reason = (page, reason) if reason else None
        here = BY_KEY[ai.provider_key]
        self.cloud_key = None if here.local else here.key
        AISetupGuide.open_now = True
        with ui.dialog() as self.dialog, ui.card().classes("sc-guide"):
            with ui.element("div").classes("sc-guide-head"):
                self.title = Text("h3", "")
                if not first:
                    with HtmlButton("", self.dialog.close, classes="tb icon").props(
                        f'aria-label="{q(tx("common.close"))}" '
                        f'title="{q(tx("ai_setup.close_esc"))}"'
                    ):
                        ui.html(app_icon("dismiss", 18), sanitize=False).style("display:flex")
            self.body = ui.element("div").classes("sc-guide-body")
            self.foot = ui.element("div").classes("sc-guide-foot")
        if first:
            self.dialog.props("persistent")  # a choice is needed: set up, or later
        self.dialog.on("hide", self._closed)
        self.show(page)
        self.dialog.open()

    def _closed(self) -> None:
        AISetupGuide.open_now = False
        self.dialog.delete()
        if self.on_close:
            self.on_close()

    # ------------------------------------------------------------ framework
    def redraw(self) -> None:
        self.show(self.page)

    def show(self, page: str) -> None:
        self.page = page
        self.title.text = TITLES[page]
        self.body.clear()
        self.foot.clear()
        with self.body:
            if self.reason and self.reason[0] == page:
                Text("div", tx("ai_setup.set_up_ai_first", reason=self.reason[1])).classes(
                    "sc-guide-reason"
                )
            getattr(self, f"_page_{page}")()

    def _done(self) -> None:
        """Set up, or put off: the guide no longer opens at the start."""
        self.hints.stop(HINT)
        self.dialog.close()

    def _later(self) -> None:
        self._done()
        ui.notify(tx("ai_setup.you_can_set_up_ai"))

    async def _next(self) -> None:
        problem = await self.ai.readiness()
        if self.body.is_deleted:
            return
        if problem:
            ui.notify(problem.reason, type="warning")
            return
        self.show("done")

    def _back(self) -> None:
        with self.foot:
            HtmlButton(tx("common.back"), lambda: self.show("choose"), classes="btn")
            ui.element("div").classes("grow")

    # ------------------------------------------------------------ pages
    def _page_choose(self) -> None:
        Text(
            "p",
            tx("ai_setup.sciribe_s_ai_explains_rewrites"),
        ).classes("sc-guide-text")
        with ui.element("div").classes("sc-compare"):
            for i, row in enumerate(COMPARISON):
                for j, cell in enumerate(row):
                    Text("div", cell).classes(
                        "sc-compare-cell"
                        + (" head" if i == 0 else "")
                        + (" label" if j == 0 else "")
                    )
        with ui.element("ul").classes("sc-guide-notes"):
            for note in (POLICY_NOTE, VERIFIED_NOTE, INTERNET_NOTE):
                Text("li", note)
        Text("div", DISCLAIMER).classes("sc-set-help")
        with self.foot:
            if self.first:
                HtmlButton(tx("ai_setup.set_up_ai_later"), self._later, classes="tb link")
            ui.element("div").classes("grow")
            HtmlButton(tx("ai_setup.use_a_cloud_model"), lambda: self.show("cloud"), classes="btn")
            HtmlButton(tx("ai_setup.use_this_computer"), lambda: self.show("local"), classes="pri")

    def _page_local(self) -> None:
        if self.ai.provider_key != "ollama":
            self.ai.choose_provider("ollama")
        Text("div", tx("ai_setup.this_computer")).classes("sc-set-group")
        computer = ui.element("div").classes("w-full")
        with computer:
            Text("div", tx("common.checking")).classes("sc-set-help")
        Text("div", tx("ai_setup.ollama")).classes("sc-set-group")
        ollama = ui.element("div").classes("w-full")
        with ollama:
            Text("div", tx("ai_setup.looking_for_ollama")).classes("sc-set-help")
        model = ui.element("div").classes("w-full")
        Text(
            "div",
            tx("ai_setup.ollama_s_installer_may_set"),
        ).classes("sc-set-help sc-guide-gap")
        ui.timer(0.05, lambda: self._local_state(computer, ollama, model), once=True)
        self._back()
        with self.foot:
            HtmlButton(tx("common.next"), self._next, classes="pri")

    async def _local_state(self, computer, ollama, model, *, checked: bool = False) -> None:
        """What is already done is said in one line; what isn't is shown in full."""
        if not checked:
            result = await self._show_hardware(computer)
            if result and not result.local_ok and not computer.is_deleted:
                with computer:
                    HtmlButton(
                        tx("ai_setup.use_a_cloud_model_instead"),
                        lambda: self.show("cloud"),
                        classes="btn",
                    )
        manager = self.ai.ollama
        status = await manager.status() if manager else None
        if ollama.is_deleted:
            return
        if status and status.state == "stopped" and self.settings.get("ollama").auto_start:
            ollama.clear()
            with ollama:
                Text("div", tx("ai_setup.starting_ollama")).classes("sc-set-help")
            await manager.ensure_running()
            status = await manager.status()
            if ollama.is_deleted:
                return
        ollama.clear()
        with ollama:
            if status is None or status.state == "running":
                version = f" {status.version}" if status else ""
                Text("div", tx("ai_setup.ollama_is_running", version=version)).classes(
                    "sc-guide-ok"
                )
            elif status.state == "remote":
                Text("div", status.message).classes("sc-set-note error")
            elif status.state == "stopped":
                Text("div", tx("ai_setup.ollama_is_installed_but_not")).classes("sc-set-help")
                HtmlButton(tx("ai_setup.start_ollama"), self._start_ollama_here, classes="btn")
            else:
                self._install_guide()  # checked again every few seconds
        if status is None or status.state == "running":
            model.clear()
            with model:
                Text("div", tx("ai_setup.model")).classes("sc-set-group")
                self._model_rows(BY_KEY["ollama"])
        elif status.state == "missing":
            ui.timer(
                4,
                lambda: (
                    None
                    if ollama.is_deleted
                    else self._local_state(computer, ollama, model, checked=True)
                ),
                once=True,
            )

    async def _start_ollama_here(self) -> None:
        if not await self.ai.ollama.start():
            ui.notify(tx("ai_setup.ollama_did_not_start_its"))
        self.redraw()

    def _page_cloud(self) -> None:
        clouds = {p.key: p.name + (LATER if p.later else "") for p in CATALOG if not p.local}
        if self._offline():
            Text("div", tx("ai_setup.you_are_offline_a_cloud")).classes("sc-guide-reason")
        with self._row(tx("ai_setup.provider"), tx("ai_setup.each_needs_an_account_with")):
            self._grey_later(
                self._select(clouds, self.cloud_key, lambda e: self._pick_cloud(e.value))
            ).props(f'placeholder="{q(tx("ai_setup.choose_a_provider"))}"')
        if self.cloud_key:
            info = BY_KEY[self.cloud_key]
            if info.note:
                Text("div", info.note).classes("sc-set-help")
            key = self.ai.secrets.get(info.key)
            if key:
                if self.ai.provider_key != info.key:
                    self.ai.choose_provider(info.key)
                with self._row(tx("ai_setup.api_key"), tx("ai_setup.kept_in_this_computer_s")):
                    Text("span", tx("ai_setup.saved", key=Secrets.masked(key))).classes(
                        "sc-api-saved"
                    )
                    HtmlButton(tx("common.test"), lambda: self._test_key(info), classes="tb boxed")
                self._model_rows(info)
            else:
                self._key_steps(info)
            with ui.element("div").classes("sc-guide-cost"):
                Text(
                    "span",
                    tx("ai_setup.you_pay_per_use_separately", company=info.company),
                )
                HtmlButton(
                    tx("ai_setup.prices"), lambda: open_link(info.pricing_page), classes="tb link"
                ).props(f'title="{q(info.pricing_page)}"')
        self._back()
        with self.foot:
            HtmlButton(tx("common.next"), self._next, classes="pri")

    def _pick_cloud(self, key: str) -> None:
        if BY_KEY[key].later:  # greyed in the list; in case it is chosen anyway
            ui.notify(f"{BY_KEY[key].name}: {BY_KEY[key].later}")
            self.redraw()
            return
        self.cloud_key = key
        self.redraw()

    def _key_steps(self, info) -> None:
        Text("div", tx("ai_setup.what_you_ll_need")).classes("sc-set-group")
        Text(
            "div",
            tx("ai_setup.an_account_at_credit_or", company=info.company),
        ).classes("sc-set-help")
        with ui.element("ol").classes("sc-guide-steps"):
            with ui.element("li"):
                Text("span", tx("ai_setup.sign_in_at_and_add", company=info.company))
                HtmlButton(
                    tx("ai_setup.open_billing"),
                    lambda: open_link(info.billing_page),
                    classes="tb link",
                ).props(f'title="{q(info.billing_page)}"')
            with ui.element("li"):
                Text("span", tx("ai_setup.create_an_api_key_and"))
                HtmlButton(
                    tx("ai_setup.create_a_key"), lambda: open_link(info.key_page), classes="tb link"
                ).props(f'title="{q(info.key_page)}"')
            with ui.element("li"):
                Text("span", tx("ai_setup.paste_it_here_it_is"))
                with ui.element("div").classes("sc-api-key"):
                    box = (
                        ui.input(placeholder=tx("ai_setup.paste_the_key"))
                        .props("dense outlined type=password autocomplete=off spellcheck=false")
                        .classes("grow")
                    )
                    box.on("keydown.enter", lambda: self._save_and_test(info, box.value))
                    HtmlButton(
                        tx("ai_setup.save_and_test"),
                        lambda: self._save_and_test(info, box.value),
                        classes="tb boxed",
                    )

    async def _save_and_test(self, info, value: str) -> None:
        """Keep the key, then ask the provider for its models with it (PLAN.md §8.2)."""
        try:
            self.ai.secrets.set(info.key, value or "")
        except SecretsError as exc:
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        note = ui.notification(
            tx("ai_setup.testing_the_key_with", company=info.company), spinner=True, timeout=None
        )
        try:
            await PROVIDERS.get(info.key)(api_key=value.strip()).list_models()
        except KeyRefused as exc:
            note.dismiss()
            self.ai.secrets.delete(info.key)  # a refused key is of no use
            why = str(exc).replace(" Check it in Settings → AI.", "")
            ui.notify(
                tx("ai_setup.copy_it_again_and_paste", why=why), type="warning", multi_line=True
            )
            return
        except ProviderError as exc:  # unreachable: keep the key, say why
            note.dismiss()
            ui.notify(tx("ai_setup.the_key_is_saved_but", exc=exc), multi_line=True)
        else:
            note.dismiss()
            ui.notify(tx("ai_setup.connected_to", company=info.company))
        self.ai.key_changed(info.key)
        self.ai.choose_provider(info.key)
        self.redraw()

    def _page_done(self) -> None:
        info = BY_KEY[self.ai.provider_key]
        where = (
            tx("ai_setup.local_your_text_stays_on", name=info.name, model=self.ai.model)
            if info.local
            else tx(
                "ai_setup.cloud_your_text_is_sent",
                name=info.name,
                model=self.ai.model,
                company=info.company,
            )
        )
        Text("div", where).classes("sc-guide-ok")
        Text(
            "p",
            tx("ai_setup.select_text_in_your_paper"),
        ).classes("sc-guide-text")
        Text("div", INTERNET_NOTE).classes("sc-set-help")
        with self.foot:
            ui.element("div").classes("grow")
            HtmlButton(tx("ai_setup.start_writing"), self._done, classes="pri")
