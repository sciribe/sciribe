"""The PDF in a citation style other than the template's (PLAN.md §3, step 6a-2)."""

from sciribe.core.latex.writer import (
    EMPTY_LIST,
    html_to_latex,
    printed_cites,
    with_printed_citations,
)

PAPER = (
    "\\documentclass{IEEEtran}\n\\begin{document}\n"
    "\\bstctlcite{IEEEexample:BSTcontrol}\n"
    "Deep work~\\cite{smith2021deep} and more \\citep[p.~5]{lee2020}.\n"
    "\\nocite{other}\n"
    "\\renewcommand{\\refname}{References}\n"
    "\\bibliographystyle{IEEEtran}\n\\bibliography{references}\n"
    "\\end{document}\n"
)


def test_html_to_latex():
    assert html_to_latex("<i>Nature</i> 5") == "\\textit{Nature} 5"
    assert html_to_latex("<sup>1,2</sup>") == "\\textsuperscript{1,2}"
    assert html_to_latex('<span style="font-variant:small-caps;">Smith</span>') == "\\textsc{Smith}"
    assert html_to_latex("Smith &amp; Müller, 50%") == "Smith \\& Müller, 50\\%"
    url = html_to_latex("https://doi.org/10.1/x")
    assert "/\\allowbreak{}" in url and url.startswith("https:")


def test_the_body_citations_in_order():
    found = [m.group() for m in printed_cites(PAPER)]
    assert found == ["\\cite{smith2021deep}", "\\citep[p.~5]{lee2020}"]


def test_numbered_list_and_citations():
    printed = {
        "texts": ["[1]", "[2, p. 5]"],
        "entries": [
            {"id": "smith2021deep", "label": "[1]", "html": "J. Smith, <i>Deep</i>."},
            {"id": "lee2020", "label": "[2]", "html": "K. Lee, Work."},
        ],
    }
    out = with_printed_citations(PAPER, printed)
    assert "Deep work~[1] and more [2, p. 5]." in out
    assert "\\begin{thebibliography}{[1]}" in out
    assert "\\item[{[1]}] J. Smith, \\textit{Deep}." in out
    assert "\\bibliographystyle" not in out and "\\bibliography{" not in out
    assert "\\nocite{other}" in out  # not printed, left as it is


def test_raised_citations_take_no_space_before():
    printed = {"texts": ["<sup>1</sup>", "<sup>2</sup>"], "entries": []}
    out = with_printed_citations(PAPER, printed)
    assert "Deep work\\textsuperscript{1} and more\\textsuperscript{2}." in out
    assert EMPTY_LIST in out


def test_author_date_list_hangs_without_labels():
    printed = {
        "texts": ["(Smith, 2021)", "(Lee, 2020, p. 5)"],
        "entries": [{"id": "lee2020", "label": "", "html": "Lee, K. (2020). Work."}],
    }
    out = with_printed_citations(PAPER, printed)
    assert "\\item[] Lee, K. (2020). Work." in out
    assert "\\setlength{\\itemindent}{-\\leftmargin}" in out


def test_hidden_list_removed():
    paper = PAPER.replace(
        "\\bibliographystyle{IEEEtran}\n\\bibliography{references}\n",
        "\\bibliographystyle{IEEEtran}\n{\\setbox0=\\vbox{\\bibliography{references}}}\n\n",
    )
    out = with_printed_citations(paper, {"texts": ["(Smith, 2021)", "(Lee, 2020)"], "entries": []})
    assert "\\bibliography" not in out and "thebibliography" not in out


def test_another_count_leaves_the_source():
    assert with_printed_citations(PAPER, {"texts": ["[1]"], "entries": []}) == PAPER


def test_an_unread_citation_stays():
    out = with_printed_citations(PAPER, {"texts": [None, "[1]"], "entries": []})
    assert "\\cite{smith2021deep}" in out and "more [1]." in out
