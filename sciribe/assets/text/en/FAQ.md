# Getting started

## What is Sciribe, and who is it for?

Sciribe is a free editor for scientific papers, with an AI assistant. You write in a Word-like view or in LaTeX. Sciribe lays out the paper with the template of your journal or conference. It is for researchers and students who write papers and want AI help that they can check.

## Is Sciribe free? What can cost money?

Sciribe is free. It has no ads and no tracking. Cloud AI providers charge you per use. You pay them directly, not us. AI on your own computer (through Ollama) is free. The OpenAlex key for literature search is free too.

## Can I use Sciribe without AI?

Yes. Writing, the preview, references, citation checks, import and export all work without AI. Only the AI actions need a model: for example Refine, Find citations, Literature review and Fix with AI. Set up AI at any time in AI → Change model.

## Do I need to know LaTeX?

No. New papers open in the Word view. There you write, format and add figures, tables, equations and citations without LaTeX. The LaTeX view is there if you want it. Sciribe includes the program that makes the PDF, so you don't need to install TeX.

## Do I need to register? What does it give me?

No. Sciribe works the same without registration. If you register, you can get an e-mail when a new version is out. That is the only e-mail we send. To remove your registration, use Help → Register → Remove.

# Writing and layout

## Why does the editor look different from the PDF?

You write in the Word view. It shows your text in one column, at a size that is easy to read on screen. Your template sets the layout of the paper: the columns, the font and size, and the page size. The preview and the exported PDF show this layout. The page breaks in the Word view come from the preview. They update a second or two after you stop typing.

## Why does the page count change while I type, and why do pages turn yellow or red?

Sciribe counts the pages of the latest preview. The preview updates a second or two after you stop typing, so the count follows. You can set a page limit in the template dialog (Limits). The preview then marks the last page allowed in yellow and the pages over the limit in red. The page count in the status bar turns red when the paper is over the limit.

## Can I switch between the Word and LaTeX views at any time? Do I lose anything?

Yes, you can switch at any time. Both views show the same paper, so you lose nothing. LaTeX that the Word view can't show becomes a LaTeX block. You see it in the Word view, but you edit it in the LaTeX view. If you edit the preamble by hand, the PDF follows your preamble, not the values in the template dialog.

## Can I work with co-authors who use Word or Overleaf?

Yes. Export to Word (.docx): your tracked changes and comments become Word's own. Export to LaTeX (.zip) for Overleaf: you get main.tex, references.bib and the figures. You can also import their files. From a Word file, Sciribe keeps their comments and tracked changes. From a LaTeX file, Sciribe keeps only the comments that Sciribe wrote. It keeps no tracked changes. See [Import and export](guide:import-and-export).

# AI

## Cloud AI or AI on this computer: which should I choose?

Cloud AI gives the best results and is fast. It sends your text to the provider and costs money per use. AI on this computer is free and your text stays here, but the results are weaker and slower. Local AI needs at least 16 GB of memory and 10 GB of free disk. The AI setup checks your computer and tells you what it can run. See [Set up AI](guide:set-up-ai).

## Where does my text go when I use AI?

Only to the provider that you chose, or to Ollama on your computer. For an action, Sciribe sends the selected text and some context: the title, the abstract, the outline and the section around the selection. Literature databases get only search words or IDs, never your paper.

## What does "Recommended" mean next to a model?

We tested the models on tasks like Sciribe's: finding claims, judging citations, rewriting and answering questions. For each provider, we recommend the model with the best results for its price. For AI on your computer, we recommend the best model that fits its memory. No provider pays for this.

## How much will the AI cost me?

That depends on the provider, the model and how much you use it. The $ marks next to each model show its cost for our test tasks. AI → Usage this month shows your requests and tokens, as each provider reports them. Your provider's own billing page shows what you pay.

## Can the AI change my paper without me knowing?

No. Each AI edit is a tracked change, marked "Changed by the AI". You accept or reject it. The History tab lists every AI action on the paper. A setting, Apply AI edits directly, skips the tracked changes, but it is off unless you turn it on.

## Can I trust the AI's citations?

Check them. Sciribe confirms that each cited paper exists: its DOI, arXiv ID or PubMed ID must lead to a paper with the same title and first author. But a paper that exists does not always support the claim. Read the papers before you submit.

## Does my journal allow AI help?

Journals and universities have their own rules on AI. Read them before you submit. The History tab shows what the AI did in your paper. This helps you to say how you used AI.

# References

## Where do the references come from?

From scholarly databases: Crossref, doi.org and PubMed always, and OpenAlex, arXiv, Semantic Scholar and Open Library when they are on. You can also add your Zotero library. Turn the sources on or off in Settings → Reference search.

## Why do I need an OpenAlex key, and what is the daily limit?

OpenAlex is the largest open database of papers. Find citations, Refine & cite and Literature review search it. The key is free: make an account at openalex.org and paste the key in Settings → Reference search. The key gives you a number of searches each day. Settings shows how many are left. When they are used up, those actions stop until the searches come back. See [Get an OpenAlex key](guide:set-up-ai#get-an-openalex-key).

## What do the marks next to a reference mean?

- ✓: verified. The ID leads to a paper with the same title and first author.
- Details differ: the source has another title or first author. Keep yours or use the source's.
- Not found: the source doesn't know this ID. Check it.
- No longer found: the source had it, but not now.
- Retracted or Withdrawn: the paper was taken back. Think again before you cite it.

# Templates and export

## My journal's template isn't in the list. What can I do?

Make it from a file. In the template dialog, click Change template, then From a template (LaTeX .zip, .cls or .tex, Word .docx or .dotx, or PDF) or From an existing paper. The AI can read the rules in it, like the page limit and the abstract length. You confirm them. Then save it as your own template. See [Make a template from a file](guide:templates#make-a-template-from-a-file).

## Which file do I send to the journal?

Read the journal's instructions. Most journals take a PDF for review. For the final version, many ask for the source: send the LaTeX .zip or the Word file. Sciribe exports all three, from File → Export.

## Can I open a paper I already wrote?

Yes, if it is LaTeX or Word. Use File → Import for .tex, .zip, .tar.gz and .docx files, including Overleaf and arXiv downloads. Sciribe makes a new paper and does not change your file. PDF import comes in a later version. See [Import a LaTeX or Word paper](guide:import-and-export#import-a-latex-or-word-paper).

# Files and privacy

## Where are my papers saved, and in what format?

In Documents/Sciribe, unless you choose another folder. Each paper is one .sciribe file. It holds the text, the references, the figures, the comments and the AI history.

## What if Sciribe crashes, or I close it without saving?

While you have unsaved changes, Sciribe keeps a recovery copy every 30 seconds. After a crash, it offers you that copy. AutoSave saves your paper 30 seconds after you stop typing. File → Version history keeps earlier versions of each paper on this computer. See [Saving and versions](guide:saving-and-versions).

## What leaves my computer?

Only what you ask for. AI requests go to the provider that you chose. Literature searches and citation checks send search words or IDs. Model downloads go through Ollama. Registration and anonymous statistics are optional and off until you turn them on. Your papers stay on your computer.

## Where does Sciribe keep my API keys?

In your system's keychain: the Keychain on macOS, the Credential Manager on Windows, or the Secret Service on Linux. Sciribe never writes a key to a file. Sciribe removes keys from its log. See [Add, test or remove an API key](guide:set-up-ai#add-test-or-remove-an-api-key).

# Help

## How do I report a problem?

Write to hello@sciribe.org. Say what you did, what you expected and what happened. Attach Sciribe's log if you can. Sciribe removes keys from it. It is the file logs/sciribe.log in Sciribe's folder:

- macOS: ~/Library/Application Support/Sciribe
- Windows: %APPDATA%\Sciribe
- Linux: ~/.config/sciribe
