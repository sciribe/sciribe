# Import and export

You can import a paper from LaTeX or Word, and export your paper as PDF, Word or LaTeX. This chapter tells you how.

## Import a LaTeX or Word paper

1. Choose **File → Import (LaTeX, Word)**.
2. Choose a .tex, .zip, .tar.gz or .docx file. A .zip can be an Overleaf download or an arXiv source.
3. Wait while Sciribe reads the paper. If Sciribe uses the AI, you can click **Skip the AI**.
4. Read the report. Click **OK**.
5. Choose **File → Save** to save the new paper.

The import makes a new paper. It doesn't change your file. If the current window is empty, the paper opens there. Otherwise, it opens in a new window.

PDF import is not available yet. For .doc or .odt files, save them as .docx first.

## Know what an import keeps

- **From LaTeX:** the title, authors, abstract and keywords, the headings and text, figures, tables, equations and references. LaTeX that the Word view can't show becomes a LaTeX block, so nothing is lost. Sciribe keeps the comments that Sciribe wrote, but no tracked changes.
- **From Word:** the styles, formatting, links, footnotes, comments with replies, tracked changes, equations, pictures, tables and citation fields from Zotero or Mendeley.

Sciribe looks up references that are only text. If you set up AI, the AI reads the parts that Sciribe can't read by itself. The report counts what Sciribe found and tells you what to check. Things to check are comments by "Import" in the paper. Changes that the import made to the text are tracked changes.

If the paper's template is new, the report offers **Save as one of your templates**.

## Export your paper

1. Choose **File → Export (PDF, .docx, LaTeX .zip)** (⌘E; Windows/Linux: Ctrl+E). You can also click the PDF button in the Preview tab.
2. If the paper is not saved, Sciribe asks you to save it first.
3. Choose the format: PDF, Word (.docx) or LaTeX (.zip). Choose the name and folder.
4. Answer the questions, if Sciribe asks any. Click **Export**.

The export doesn't change your paper.

## Know what each export contains

- **PDF:** the paper as the preview shows it. You can add the comments as PDF notes.
- **Word (.docx):** the template's page size, columns and fonts, Word styles, footnotes, comments and cross-references that Word can update. Pending changes become Word tracked changes. You can export citations as Zotero fields, so that Zotero can update them in Word. Word lays out the pages itself, so page breaks can differ a little from the PDF.
- **LaTeX (.zip):** main.tex, references.bib, the figures, the template's files and the PDF. You can upload it to Overleaf. Sciribe can import it again.

## Answer the export questions

Sciribe asks only when something applies:

- **Pending changes** (PDF and LaTeX): the export shows them as the preview does. To decide them first, click **Review them first**.
- **Blocks that can't print:** Sciribe leaves them out. To fix them first, click **Fix it first**.
- **Colours:** if the template doesn't allow colour, choose **Remove colours in the export** or **Keep them**.
