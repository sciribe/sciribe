"""AI rewrites of selected LaTeX are refused when they break it (step 10b)."""

from sciribe.core.latex.check import latex_problems, without_fence

ORIGINAL = (
    r"Soils dry \textbf{fast} in $T > 30$ conditions \cite{smith2020, lee2019}; "
    r"see Fig.~\ref{fig:a}.\label{sec:x}"
    "\n\\begin{itemize}\n\\item one\n\\end{itemize}"
)


def test_a_good_rewrite_passes():
    revised = ORIGINAL.replace("dry", "lose water").replace("fast", "quickly")
    assert latex_problems(ORIGINAL, revised) == []


def test_braces_maths_and_environments():
    assert "braces that don't match" in latex_problems(ORIGINAL, ORIGINAL.replace("fast}", "fast"))
    assert "maths left open" in latex_problems(ORIGINAL, ORIGINAL.replace("$T > 30$", "$T > 30"))
    assert "environments left open (itemize)" in latex_problems(
        ORIGINAL, ORIGINAL.replace("\\end{itemize}", "")
    )
    theorem = "\\begin{theorem}\nIt holds.\n\\end{theorem}"
    assert latex_problems(theorem, theorem.replace("theorem", "lemma")) == [
        "environments removed (theorem)"
    ]


def test_new_environments_are_fine_when_they_close():
    theorem = "\\begin{theorem}[Name]\nIt holds.\n\\end{theorem}"
    assert latex_problems("", theorem) == []
    assert latex_problems(ORIGINAL, ORIGINAL + "\n" + theorem) == []
    assert latex_problems("", "\\begin{theorem}\nIt holds.") == ["environments left open (theorem)"]
    algorithm = (
        "\\begin{algorithm}\n\\caption{Sum}\n\\begin{algorithmic}[1]\n"
        "\\State $s \\gets 0$\n\\end{algorithmic}\n\\end{algorithm}"
    )
    assert latex_problems("", algorithm) == []


def test_lost_keys():
    problems = latex_problems(ORIGINAL, ORIGINAL.replace("smith2020, ", ""))
    assert problems == ["citations lost (smith2020)"]
    assert latex_problems(ORIGINAL, ORIGINAL.replace(r"\label{sec:x}", "")) == [
        "labels lost (sec:x)"
    ]
    # Reordered keys or a different cite command are fine.
    assert (
        latex_problems(
            ORIGINAL, ORIGINAL.replace(r"\cite{smith2020, lee2019}", r"\citep{lee2019,smith2020}")
        )
        == []
    )


def test_only_what_was_right_is_required():
    broken = r"An open { brace and $x"
    assert latex_problems(broken, broken + " more") == []


def test_escaped_characters_dont_count():
    text = r"Costs \$5 and 50\% of \{a\}"
    assert latex_problems(text, text) == []


def test_fence():
    assert without_fence("```latex\nText \\emph{a}.\n```") == "Text \\emph{a}."
    assert without_fence("Plain") == "Plain"
