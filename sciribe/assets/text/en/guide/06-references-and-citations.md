# References and citations

This chapter tells you how to add references, cite them, choose the citation style and let the AI find papers to cite.

## Add a reference

1. Choose **References → Add reference**.
2. Type or paste a DOI, an ISBN, a PubMed ID, a title with an author, or a reference as written in a paper.
3. Click **Add**. Sciribe looks it up.
4. Tick the correct paper. Click **Add**.

You can also paste BibTeX, RIS or EndNote. Sciribe adds it at once. If the paper is already in your references, Sciribe says so.

## Import references from a file

1. Choose **References → Import references**.
2. Choose a .bib, .ris, .enw or .json file. Click **Open**.

Sciribe adds the references at once. If a key is already used or two entries look like the same paper, Sciribe tells you.

From a PDF, Sciribe reads the DOI or title on the first page and looks up the paper.

## Use your Zotero library

Sciribe can search your Zotero library when you add references and when the AI finds papers.

1. Start Zotero 7.
2. In Zotero, open **Settings → Advanced** and allow other apps to connect.
3. In Sciribe, open **Settings → Plugins** and turn on **Zotero**.

When the status shows **Connected**, Sciribe searches your Zotero library too. Your library stays on your computer.

## Cite a reference

1. Put the cursor where the citation goes.
2. Choose **Insert → Citation** (⇧⌘C; Windows/Linux: Ctrl+Shift+C), or click the citation button on the toolbar.
3. Type part of the author, title or year.
4. Press Enter, or click the reference.

This searches only the references in your paper. To add a new one, click **Add reference** at the bottom of the box.

To add a page number, write the citation in the LaTeX view, for example \cite[p.~5]{key}.

## Add the reference list

Click **+ References** at the end of the paper. The list always comes last. It shows only the references that the paper cites.

## Edit or remove a reference

1. Open the **References** tab in the side panel.
2. Find the reference. Click **Edit** or **Remove**.

When you change a key, Sciribe changes every citation that uses it. When you remove a cited reference, Sciribe also removes its citations. **Undo** brings both back.

## Choose the citation style

1. Click **Citation style** in the template bar.
2. Choose a style.

The first style in the list is the template's style. To get more styles, choose **More styles**, type a journal or style name and click the style. Sciribe downloads it.

## Check your references

Sciribe checks each reference at its official source, such as doi.org or Crossref. A ✓ shows when the title and first author match. Sciribe marks references that are retracted, withdrawn or not found, and references whose details differ.

To fix problems:

1. Choose **References → Tidy up references**.
2. Use the buttons in each group. The groups show retracted papers, published versions of preprints, papers that show twice and missing details. They also show references that the paper doesn't cite and names in capitals.
3. Click **Done**.

Each fix is one Undo step.

## Find papers to cite with AI

1. Select text, or put the cursor in a sentence.
2. Click **Find citations** on the AI bar.
3. In the comment, click **Insert** to cite a paper, or **Dismiss** to remove it.

Find citations needs AI and an OpenAlex key. See [Get an OpenAlex key](guide:set-up-ai#get-an-openalex-key). It doesn't change your text. When you insert a paper, Sciribe adds it to your references and cites it at the end of its sentence. The new citation is a tracked change.

## Check the citations that are already there

Find citations, Refine & cite and the literature review also check the citations in the text. Under **Already cited**, Sciribe marks a citation that doesn't support its sentence, contradicts it or is retracted.

- Click **Replace with** to cite a suggested paper instead.
- Click **Remove** to take the citation out.
- Click **Dismiss** to keep it.

Sciribe remembers citations that passed. It checks them again only when their sentence changes.
