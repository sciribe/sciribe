"""AI → Usage this month (PLAN.md §8.2): the tokens used, exactly as the providers
reported them, per provider, model and action; earlier months with the arrows. No money
estimates: each cloud provider's own pricing and billing pages instead."""

from __future__ import annotations

from datetime import date

from nicegui import ui

from sciribe.core.actions import ACTIONS
from sciribe.core.ai.providers.catalog import BY_KEY
from sciribe.core.text import month_year, tx
from sciribe.services.system import open_link
from sciribe.services.usage import Count, UsageLog, this_month
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon

ACTION_NAMES = {"model_test": tx("usage.model_test")}


def action_name(key: str) -> str:
    if key in ACTION_NAMES:
        return ACTION_NAMES[key]
    try:
        return ACTIONS.get(key).name
    except KeyError:
        return key


def month_name(month: str) -> str:
    year, number = (int(x) for x in month.split("-"))
    return month_year(date(year, number, 1))


class UsageDialog:
    def __init__(self, log: UsageLog) -> None:
        self.log = log
        self.months = sorted({*log.months(), this_month()})
        self.index = len(self.months) - 1
        with ui.dialog() as self.dialog, ui.card().classes("sc-guide sc-usage"):
            with ui.element("div").classes("sc-guide-head"):
                Text("h3", tx("usage.ai_usage"))
                with ui.element("div").classes("sc-usage-months"):
                    self.back = HtmlButton("‹", lambda: self._move(-1), classes="tb icon").props(
                        f'aria-label="{q(tx("usage.earlier_month"))}" '
                        f'title="{q(tx("usage.earlier_month"))}"'
                    )
                    self.label = Text("span", "")
                    self.ahead = HtmlButton("›", lambda: self._move(1), classes="tb icon").props(
                        f'aria-label="{q(tx("usage.later_month"))}" '
                        f'title="{q(tx("usage.later_month"))}"'
                    )
                with HtmlButton("", self.dialog.close, classes="tb icon").props(
                    f'aria-label="{q(tx("common.close"))}" title="{q(tx("usage.close_esc"))}"'
                ):
                    ui.html(app_icon("dismiss", 18), sanitize=False).style("display:flex")
            self.body = ui.element("div").classes("sc-guide-body")
        self.dialog.on("hide", self.dialog.delete)
        self._show()
        self.dialog.open()

    def _move(self, step: int) -> None:
        self.index = max(0, min(len(self.months) - 1, self.index + step))
        self._show()

    def _show(self) -> None:
        month = self.months[self.index]
        self.label.text = month_name(month)
        if self.index == 0:
            self.back.props(add="disabled")
        else:
            self.back.props(remove="disabled")
        if self.index == len(self.months) - 1:
            self.ahead.props(add="disabled")
        else:
            self.ahead.props(remove="disabled")
        data = self.log.month(month)
        self.body.clear()
        with self.body:
            if not data:
                Text("p", tx("usage.no_ai_requests_in", month=month_name(month))).classes(
                    "sc-guide-text"
                )
            for provider, models in data.items():
                info = BY_KEY.get(provider)
                name = info.name if info else provider
                local = bool(info and info.local)
                with ui.element("div").classes("sc-usage-provider"):
                    Text("div", name).classes("sc-usage-name")
                    Text(
                        "div",
                        tx("usage.free_on_this_computer")
                        if local
                        else tx("usage.cloud_billed_per_token"),
                    ).classes("sc-set-help")
                for model, actions in models.items():
                    self._table(model, actions)
                if info and not local:
                    with ui.element("div").classes("sc-guide-cost"):
                        Text(
                            "span",
                            tx("usage.s_own_usage_page_is", company=info.company),
                        )
                        HtmlButton(
                            tx("usage.prices"),
                            lambda i=info: open_link(i.pricing_page),
                            classes="tb link",
                        ).props(f'title="{q(info.pricing_page)}"')
                        HtmlButton(
                            tx("usage.billing"),
                            lambda i=info: open_link(i.billing_page),
                            classes="tb link",
                        ).props(f'title="{q(info.billing_page)}"')
            Text(
                "div",
                tx("usage.as_each_provider_reports_it"),
            ).classes("sc-set-help sc-guide-gap")

    @staticmethod
    def _table(model: str, actions: dict[str, Count]) -> None:
        Text("div", model).classes("sc-usage-model")
        with ui.element("div").classes("sc-usage-table"):
            for cell in ("", tx("usage.requests"), tx("usage.tokens_in"), tx("usage.tokens_out")):
                Text("div", cell).classes("sc-usage-cell head")
            total = Count()
            for action, n in sorted(actions.items(), key=lambda a: action_name(a[0])):
                total.add(n)
                Text("div", action_name(action)).classes("sc-usage-cell label")
                for value in (n.requests, n.input_tokens, n.output_tokens):
                    Text("div", f"{value:,}").classes("sc-usage-cell")
            if len(actions) > 1:
                Text("div", tx("usage.total")).classes("sc-usage-cell label total")
                for value in (total.requests, total.input_tokens, total.output_tokens):
                    Text("div", f"{value:,}").classes("sc-usage-cell total")
