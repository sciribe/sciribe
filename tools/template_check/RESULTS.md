# Publishers' LaTeX templates through Sciribe's import

How a template made from a publisher's LaTeX file comes out (PLAN.md §12.1.171): each one
read, measured and tried with Sciribe's sample paper (a title, two authors with
affiliations and emails, an abstract, keywords, a heading, a citation, a list, an
equation, a table), as *Change template ▸ From a template* does. "Right" means the PDF
compiled and shows the sample's title, authors and abstract, not the template's own
sample text. Run again with:

    uv run python tools/template_check/check.py FOLDER

## Run of 2026-12-22

Templates downloaded on 2026-12-22 to a scratch folder (not kept: their licences vary),
with the User-Agent `Sciribe/0.0.1 (https://sciribe.org; mailto:hello@sciribe.org)`:

- CTAN (mirrors.ctan.org/macros/latex/contrib/…): IEEEtran, aastex, elsarticle, llncs,
  mnras, oup-authoring-template, revtex.
- Publishers: Elsevier's els-cas-templates (the user's download), Springer Nature's
  LaTeX template (resource-cms.springernature.com), Taylor & Francis Interact
  (tandf.co.uk), MDPI (mdpi-res.com), Frontiers (frontiersin.org).
- ACM: its site refuses scripts; the zip was made of TeX Live 2026's acmart.cls,
  sample-sigconf.tex and ACM-Reference-Format.bst, as ACM's own has them.
- Not reached (moved or refused): PLOS, Copernicus, A&A, IOP, Wiley, JSS, Springer svjour3.

On the first run 3 of 12 came out right. Fixed after it, all for any class, not one
publisher: the sample chosen over a class's manual (llncsdoc.tex); a .tex the class
reads kept (MDPI's journalnames.tex); a class in a folder (Definitions/mdpi); a
package line keeping its other packages when Sciribe loads one of them (Frontiers'
url,hyperref,lineno); amssymb only where the template's fonts lack it (mnras'
newtxmath); hyperref and the citation style left to a class that sets them (MDPI);
a .bst in a folder found (Springer Nature's bst/); the sample's set-up commands kept
when the class needs them to compile (OUP's \journaltitle); the title with a short form
and the abstract as a command when the sample writes them so (OUP, Springer Nature);
elsarticle's author-year option with its author-year style. And the forms the sample
paper is tried in, when the usual one doesn't come out right: the abstract and keywords
before \maketitle, Sciribe's keywords, an \author for each name with the class's
\affiliation and \email (revtex, aastex, OUP, Springer Nature), Elsevier's authors, no
\maketitle (aastex prints the title itself).

After those fixes 11 of 13 came out right; MDPI and Frontiers did not:

- **MDPI** (mdpi.cls): sets the title, authors and abstract in the preamble
  (\Title, \Author, \abstract) and prints them before the document begins; the PDF
  showed its sample's.
- **Frontiers**: takes its authors as \def\Authors and \def\Address in the preamble
  ("Misplaced \crcr").

### Second run, with MDPI's and Frontiers' forms (2026-12-22)

Each class now gets a form of its own, chosen by the class's name (mdpi;
frontiersin…): Sciribe's numbered authors (\author{A\inst{1}\email{…} \and …},
\institute{P \and Q}) read into the pieces the class wants, as plain text (MDPI
expands them in \hypersetup and \ifthenelse): MDPI's \Title, \Author, \AuthorNames,
\address, \corres, with its title, addresses and abstract printed where Sciribe puts
\maketitle rather than before the document; Frontiers' \Authors, \Address,
\firstAuthorLast, \corrAuthor, \corrEmail. Also for any class: an .eps beside a PDF of
the same name left out and the class's \includegraphics{./logo1.eps} pointed at the PDF
(Tectonic can't include an .eps); a sample's \onecolumn after \begin{document} read as
its set-up (Frontiers measured two columns without it). Frontiers' Times and Helvetica
need T1 under XeTeX. All 13 right (Frontiers' "Measured" is before its \onecolumn and
T1: the template takes one column and Times); the pages looked at against each publisher's example
PDF.

| File | Class | Compiler | Measured | Sample paper | Time |
|---|---|---|---|---|---|
| IEEEtran.zip | IEEEtran | tectonic | Letter, 2 col, 10 pt, Latin Modern | right | 1 s |
| aastex.zip | aastex701 | tectonic | Letter, 1 col, 10 pt, Latin Modern | right, with the abstract and keywords before the title; no \maketitle (the class prints the title itself); an \author for each name | 3 s |
| acm-primary.zip | acmart | tectonic | Letter, 2 col, 9 pt, Libertine | right | 9 s |
| els-cas-templates.zip | cas-dc | tectonic | A4, 2 col, 10 pt, Times | right | 1 s |
| elsarticle.zip | elsarticle | tectonic | Letter, 1 col, 12 pt, Latin Modern | right | 1 s |
| frontiers.zip | FrontiersinHarvard | tectonic | Letter, 2 col, 12 pt, Latin Modern | right | 1 s |
| interact.zip | interact | tectonic | A4, 1 col, 11 pt, Latin Modern | right | 1 s |
| llncs.zip | llncs | tectonic | Letter, 2 col, 10 pt, Latin Modern | right | 1 s |
| mdpi2.zip | Definitions/mdpi | latexmk | A4, 1 col, 10 pt, Palatino | right | 11 s |
| mnras.zip | mnras | tectonic | A4, 2 col, 9 pt, Times | right | 2 s |
| oup.zip | oup-authoring-template | tectonic | A4, 2 col, 8 pt, Latin Modern | right, with the abstract and keywords before the title; an \author for each name | 6 s |
| revtex.zip | revtex4-2 | tectonic | Letter, 1 col, 10 pt, Latin Modern | right, with the abstract and keywords before the title; an \author for each name | 2 s |
| sn-jnl.zip | sn-jnl | tectonic | A4, 2 col, 10 pt, Latin Modern | right, with the abstract and keywords before the title; an \author for each name | 3 s |

Seen but accepted: an author's affiliation is repeated
for each author in Springer Nature's (no numbers), and OUP's affiliations aren't
printed (its \address takes a number); IEEEtran measures as Latin Modern under Tectonic
(Times isn't in its bundle).
