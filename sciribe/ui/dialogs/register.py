"""Help → Register, and the one ask after the first export (PLAN.md P5)."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

from sciribe.core.text import tx
from sciribe.services.registration import Registration, Unreachable
from sciribe.ui.dialogs.licence import show_privacy
from sciribe.ui.theme import HtmlButton, Text

UNREACHABLE = tx("register.couldn_t_reach_sciribe_org")


def _title(text: str) -> None:
    Text("h2", text).style("margin:0;font-size:18px;font-weight:600")


def show(
    registration: Registration,
    your_name: Callable[[], str] = lambda: "",
    on_stats: Callable[[bool], None] = lambda on: None,
    stats_on: Callable[[], bool] = lambda: False,
    asked: bool = False,
) -> None:
    """The form, or the registration when there is one. `asked`: after the first
    export (shown once). `your_name`: Settings → General's name, offered in the form."""
    if asked:
        registration.asked()
    if (registration.registered or registration.pending) and not asked:

        async def checked() -> None:
            await registration.check()  # removed by the e-mail's link: the form
            if registration.pending:
                _pending(registration, your_name, on_stats, stats_on)
            elif registration.registered:
                _registered(registration, your_name, on_stats, stats_on)
            else:
                _form(registration, your_name, on_stats, stats_on)

        ui.timer(0, checked, once=True)  # keeps where the dialog opens
    else:
        _form(registration, your_name, on_stats, stats_on)


def _form(
    registration: Registration,
    your_name: Callable[[], str],
    on_stats: Callable[[bool], None],
    stats_on: Callable[[], bool],
) -> None:
    given = registration.details()
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:420px") as card:
        _title(tx("register.register"))
        ui.label(tx("register.optional_sciribe_works_the_same")).classes("text-sm").style(
            "color:var(--sc-muted)"
        )
        boxes = {
            key: ui.input(label, value=given.get(key, ""), placeholder=hint)
            .classes("w-full")
            .props("dense outlined")
            for key, label, hint in (
                ("email", tx("register.e_mail"), ""),
                ("name", tx("register.name_optional"), ""),
                (
                    "field",
                    tx("register.field_of_work_optional"),
                    tx("register.e_g_biology_history"),
                ),
                ("country", tx("register.country_optional"), ""),
            )
        }
        if not boxes["name"].value and your_name():
            # Offered, not sent until Register: the user sees where it came from.
            boxes["name"].value = your_name()
            note = ui.label(tx("register.from_settings")).classes("text-xs")
            note.style("color:var(--sc-muted);margin-top:-8px")
            note.move(target_index=card.default_slot.children.index(boxes["name"]) + 1)
        news = ui.checkbox(tx("register.e_mail_me_when_a"), value=given.get("news", False))
        # The same setting as Settings → Privacy's switch, so it applies at once (not only
        # on Register): ticking it and choosing Not now still turns statistics on.
        ui.checkbox(
            tx("register.send_anonymous_usage_statistics"),
            value=stats_on(),
            on_change=lambda e: on_stats(e.value),
        )
        same = ui.label(tx("register.also_in_settings_privacy")).classes("text-xs")
        same.style("color:var(--sc-muted);margin-top:-8px;margin-left:36px")
        error = ui.label("").classes("text-sm").style("color:var(--sc-red,#b3261e)")
        error.visible = False

        before = given.get("email", "").strip().lower()

        async def send() -> None:
            details = {key: box.value or "" for key, box in boxes.items()}
            if "@" not in details["email"]:
                error.text, error.visible = tx("register.check_the_e_mail_address"), True
                return
            error.visible = False
            button.set_text(tx("register.registering"))
            button.props("disabled")
            try:
                outcome, confirm_news = await registration.register(details | {"news": news.value})
            except ValueError as exc:
                error.text, error.visible = str(exc), True
                return
            except Unreachable:
                error.text, error.visible = UNREACHABLE, True
                return
            finally:
                if not button.is_deleted:
                    button.set_text(tx("register.register"))
                    button.props(remove="disabled")
            if outcome == "wait":
                error.text, error.visible = tx("register.link_sent_recently"), True
                return
            dialog.close()
            if outcome == "pending":
                with dialog.parent_slot:
                    _pending(registration, your_name, on_stats, stats_on)
                return
            done = (
                tx("register.changes_saved")
                if before and before == details["email"].strip().lower()
                else tx("register.you_re_registered")
            )
            ui.notify(
                f"{done} {tx('register.confirm_news')}" if confirm_news else done,
                type="positive",
                timeout=10000 if confirm_news else 5000,
            )

        with ui.row().classes("w-full items-center gap-2"):
            HtmlButton(tx("register.privacy"), show_privacy, classes="tb link")
            ui.element("div").classes("grow")
            HtmlButton(tx("register.not_now"), dialog.close, classes="btn")
            button = HtmlButton(tx("register.register"), send, classes="pri")
    dialog.on("hide", dialog.delete)
    dialog.open()


def _registered(
    registration: Registration,
    your_name: Callable[[], str],
    on_stats: Callable[[bool], None],
    stats_on: Callable[[], bool],
) -> None:
    email = registration.details()["email"]
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:420px"):
        _title(tx("register.registered"))
        ui.label(email)

        def change() -> None:
            # Opened where this dialog was opened: made inside it, the form went with it.
            with dialog.parent_slot:
                _form(registration, your_name, on_stats, stats_on)
            dialog.close()

        async def remove() -> None:
            try:
                removed = await registration.remove()
            except Unreachable:
                ui.notify(UNREACHABLE, type="warning")
                return
            dialog.close()
            if removed:
                ui.notify(tx("register.you_re_removed"))
                return
            ui.notify(tx("register.we_sent_a_link_to", email=email), timeout=10000)

        with ui.row().classes("w-full items-center gap-2"):
            HtmlButton(tx("common.remove"), remove, classes="tb link")
            ui.element("div").classes("grow")
            HtmlButton(tx("common.change"), change, classes="btn")
            HtmlButton(tx("common.close"), dialog.close, classes="pri")
    dialog.on("hide", dialog.delete)
    dialog.open()


def _pending(
    registration: Registration,
    your_name: Callable[[], str],
    on_stats: Callable[[bool], None],
    stats_on: Callable[[], bool],
) -> None:
    """This computer asked to join an address already registered: waiting for the
    owner to open the e-mailed link."""
    email = registration.pending
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:420px"):
        _title(tx("register.check_your_e_mail"))
        ui.label(tx("register.open_the_link", email=email))

        async def again() -> None:
            try:
                await registration.check()
            except Unreachable:
                ui.notify(UNREACHABLE, type="warning")
                return
            if registration.pending:
                ui.notify(tx("register.not_yet"))
                return
            dialog.close()
            if registration.registered:
                ui.notify(tx("register.computer_added"), type="positive")
            else:
                ui.notify(tx("register.link_expired"))

        async def cancel() -> None:
            await registration.remove()  # forgotten here only
            dialog.close()

        with ui.row().classes("w-full items-center gap-2"):
            HtmlButton(tx("register.cancel_request"), cancel, classes="tb link")
            ui.element("div").classes("grow")
            HtmlButton(tx("register.check_again"), again, classes="btn")
            HtmlButton(tx("common.close"), dialog.close, classes="pri")
    dialog.on("hide", dialog.delete)
    dialog.open()
