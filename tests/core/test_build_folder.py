"""The preview's build folder forgets the old class's .aux when the preamble changes."""

from sciribe.core.latex.compilers.tectonic import _forget_other_preamble


def test_aux_dropped_when_preamble_changes(tmp_path):
    lncs = "\\documentclass{llncs}\n\\begin{document}x\\end{document}"
    els = "\\documentclass{elsarticle}\n\\begin{document}x\\end{document}"
    _forget_other_preamble(tmp_path, els)
    (tmp_path / "main.aux").write_text("\\emailauthor{a}{b}")
    (tmp_path / "main.tex").write_text(els)
    # The body changed only: the .aux stays, so cross-references stay settled.
    _forget_other_preamble(tmp_path, els.replace("x", "y"))
    assert (tmp_path / "main.aux").exists()
    # Another class: the .aux goes, main.tex and assets stay.
    _forget_other_preamble(tmp_path, lncs)
    assert not (tmp_path / "main.aux").exists()
    assert (tmp_path / "main.tex").exists()
