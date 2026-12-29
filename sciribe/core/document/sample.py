"""A sample paper for the prototype and the preview speed measurements."""

from __future__ import annotations

from .model import Block, Document, Span

_SECTIONS = [
    (
        "Introduction",
        [
            "Large language models are increasingly used to assist scientific writing, from "
            "drafting related-work sections to polishing the language of a manuscript. Yet most "
            "researchers still write in word processors or LaTeX editors that have no notion of "
            "where a suggestion came from, or whether a cited paper actually exists.",
            "This paper studies how an editor can make machine assistance visible and reversible. "
            "We argue that every automated change should be presented as a tracked change, and that "
            "every citation should be verified against a bibliographic database before it is "
            "inserted.",
        ],
    ),
    (
        "Related Work",
        [
            "Collaborative editors such as shared online documents popularised suggestion modes, in "
            "which edits are recorded with their author and later accepted or rejected. LaTeX "
            "editors, in contrast, rely on version control or comments in the source.",
            "Systems for citation recommendation typically rank candidate papers by textual "
            "similarity to the surrounding sentence. Few of them check whether the suggested "
            "reference supports the specific claim being made.",
        ],
    ),
    (
        "Method",
        [
            "Our editor keeps a single document model and renders it in two views: a rich-text view "
            "for writing and a LaTeX view for precise control. A live preview typesets the document "
            "with the journal's template shortly after the author stops typing.",
            "Assistance is triggered from the selection. The model's answer is compared word by word "
            "with the original text, and only the differences are recorded as insertions and "
            "deletions authored by the assistant.",
            "Citations proposed by the model are resolved against Crossref, OpenAlex and arXiv. A "
            "citation that cannot be resolved is never inserted into the document.",
        ],
    ),
    (
        "Evaluation",
        [
            "We measured the time from the last keystroke to an updated preview on a typical "
            "conference paper of about four thousand words. We also asked twelve researchers to "
            "revise a draft with and without the assistant and recorded how many suggestions they "
            "accepted, edited or rejected.",
            "Participants accepted most suggestions that only improved clarity, and rejected most "
            "suggestions that changed the meaning of a sentence. Tracked changes made it easy to "
            "tell the two apart.",
        ],
    ),
    (
        "Conclusion",
        [
            "Making assistance visible and reversible lets researchers benefit from language models "
            "without giving up control of their text. Future work will extend the approach to "
            "figures, equations and collaborative review.",
        ],
    ),
]


def sample_document(repeat: int = 1) -> Document:
    """The sample paper; `repeat` > 1 makes it longer (for speed measurements)."""
    blocks: list[Block] = []
    for r in range(repeat):
        for title, paragraphs in _SECTIONS:
            suffix = f" ({r + 1})" if repeat > 1 else ""
            blocks.append(Block("heading", [Span(title + suffix)], level=1))
            for text in paragraphs:
                blocks.append(Block("paragraph", [Span(text)]))
    blocks.insert(
        2,
        Block(
            "paragraph",
            [
                Span("Contribution. ", bold=True),
                Span("We present an editor in which machine suggestions are always "),
                Span("tracked", italic=True),
                Span(", attributable and reversible."),
            ],
        ),
    )
    abstract = (
        "Language models can help researchers write, but their suggestions are easy to "
        "accept without noticing what changed. We present an editor that shows every "
        "suggestion as a tracked change and checks every citation before it is inserted."
    )
    fields = [
        Block("title", [Span("Making Machine Assistance Visible in Scientific Writing")]),
        Block("abstract", paragraphs=[[Span("Abstract—", label=True), Span(abstract)]]),
        Block(
            "keywords",
            [Span("Index Terms—", label=True)],
            keywords=["scientific writing", "language models", "tracked changes"],
        ),
    ]
    return Document(fields + blocks)
