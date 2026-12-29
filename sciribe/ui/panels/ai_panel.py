"""The side panel's AI tab (PLAN.md §2.4): answers that leave the text as it is
(Explain, Ask's answers), newest first. Each shows what it is about, the answer as it
is written, and Stop, then Copy and Add as comment (on the passage it is about). Kept for
the session only; one worth keeping becomes a comment."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from nicegui import ui

from sciribe.core.ai.plain import plain_text
from sciribe.core.text import tx
from sciribe.ui.components.elements import AiAnswer
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon, copy_js

EXCERPT = 140  # characters of the selection shown on a card
SMALL_NOTE = tx("ai_panel.small_model_check_the_explanation")


class AnswerCard:
    def __init__(
        self,
        panel: AIPanel,
        name: str,
        excerpt: str,
        model: str,
        on_stop,
        note: str = "",
        on_close: Callable | None = None,
    ) -> None:
        self.panel = panel
        self.model = model
        self.on_close = on_close
        self.text = ""
        self.comment: HtmlButton | None = None
        self.passage_state = "ready"  # Add as comment: "added", "ready" or "gone"
        with panel.list:
            with ui.element("div").classes("sc-answer") as self.box:
                with ui.element("div").classes("sc-answer-head"):
                    Text("span", name).classes("sc-answer-name")
                    ui.element("span").classes("grow")
                    with HtmlButton("", self.close, classes="tb icon").props(
                        f'aria-label="{q(tx("ai_panel.close_this_answer"))}" '
                        f'title="{q(tx("common.close"))}"'
                    ):
                        ui.html(app_icon("dismiss", 14), sanitize=False).style("display:flex")
                flat = " ".join(excerpt.split())
                quote = flat if len(flat) <= EXCERPT else flat[: EXCERPT - 1].rstrip() + "…"
                Text("div", quote).classes("sc-answer-quote")
                if note:  # Ask: the parts of the paper the request named
                    Text("div", note).classes("sc-answer-context")
                self.answer = AiAnswer()
                with ui.element("div").classes("sc-answer-foot") as self.foot:
                    self.status = Text("span", tx("ai_panel.is_writing", model=model)).classes(
                        "sc-answer-status"
                    )
                    ui.element("span").classes("grow")
                    self.stop = HtmlButton(tx("ai_panel.stop"), on_stop, classes="tb link")
        self.box.move(target_index=0)  # newest first
        panel.empty.visible = False

    def set_text(self, text: str) -> None:
        self.text = text
        self.answer.set_text(text)

    def done(
        self,
        text: str,
        seconds: float,
        small_model: bool = False,
        on_comment: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self.set_text(text)
        if small_model:  # PLAN.md §8.5: small local models are more often wrong
            note = Text("div", SMALL_NOTE).classes("sc-answer-note")
            note.move(self.box, target_index=list(self.box).index(self.foot))
        self.status.text = f"{self.model} · {seconds:.1f} s"
        self.stop.delete()
        with self.foot:
            copy = HtmlButton(tx("ai_panel.copy"), None, classes="tb link").props(
                f'title="{q(tx("ai_panel.copy_the_answer_as_text"))}"'
            )
            copy._props["data-copy"] = plain_text(text)
            copy.on("click", js_handler=copy_js())
            if on_comment:

                async def comment() -> None:
                    self.comment_state("added" if await on_comment() else "gone")

                self.comment = HtmlButton(tx("ai_panel.add_as_comment"), comment, classes="tb link")
                self.comment_state(self.passage_state)

    def comment_state(self, state: str) -> None:
        """Add as comment as its comment and passage are: *Added as comment* while the
        comment is there; available again once it is deleted; greyed while the text
        it is about is gone (Undo can bring it back)."""
        self.passage_state = state
        if self.comment is None or self.comment.is_deleted:
            return
        self.comment.text = (
            tx("ai_panel.added_as_comment") if state == "added" else tx("ai_panel.add_as_comment")
        )
        if state == "ready":
            self.comment._props.pop("disabled", None)
            self.comment.props(f'title="{q(tx("ai_panel.keep_the_answer_as_a"))}"')
        elif state == "latex":
            self.comment.props(f'disabled title="{q(tx("ai_panel.comments_are_added_in_the"))}"')
        elif state == "added":
            self.comment.props(f'disabled title="{q(tx("ai_panel.the_answer_is_a_comment"))}"')
        else:
            self.comment.props(f'disabled title="{q(tx("ai_panel.the_text_this_answer_is"))}"')
        self.comment.update()

    def ended(self, message: str) -> None:
        """Stopped or failed: what was written so far stays."""
        self.status.text = message
        if not self.stop.is_deleted:
            self.stop.delete()

    def close(self) -> None:
        if self.on_close:
            self.on_close()
        self.box.delete()
        self.panel.empty.visible = not list(self.panel.list)


class AIPanel:
    def __init__(self, container: ui.element) -> None:
        with container:
            self.empty = Text(
                "div",
                tx("ai_panel.select_text_and_choose_explain"),
            ).classes("sc-ai-empty")
            self.list = ui.element("div").classes("sc-answer-list")

    def new_answer(
        self,
        name: str,
        excerpt: str,
        model: str,
        on_stop: Callable,
        note: str = "",
        on_close: Callable | None = None,
    ) -> AnswerCard:
        return AnswerCard(self, name, excerpt, model, on_stop, note, on_close)
