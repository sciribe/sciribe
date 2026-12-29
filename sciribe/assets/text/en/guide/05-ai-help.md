# AI help

Select text and the AI can explain it, improve it or find papers to cite. Every change from the AI is a tracked change. You accept or reject it.

## Use the AI bar

1. Select text in the Word or LaTeX view. The AI bar shows above the selection.
2. Click an action:
   - **Explain** explains the text in the AI tab. The text doesn't change.
   - **Find citations** finds papers for the claims in the text and shows them in a comment.
   - **Elaborate** expands the text.
   - **Refine** improves clarity, flow and grammar.
   - **Refine & cite** refines the text and finds papers to cite.
   - **Ask** lets you type a question or a change in your own words.

The AI menu has the same actions. The AI works on the paper's text and the abstract, one part at a time. It does one action at a time. To stop it, click **Cancel** in the status bar.

## Explain text

1. Select the text.
2. Click **Explain**.

The answer shows in the AI tab. Click **Copy** to copy it, or **Add as comment** to keep it as a comment on the text.

## Improve or expand text

1. Select the text.
2. Click **Refine** or **Elaborate**.
3. Review the tracked change. Click ✓ to accept it or ✕ to reject it.

## Find papers to cite

You need an OpenAlex key. See [Get an OpenAlex key](guide:set-up-ai#get-an-openalex-key).

1. Select the text, or put the cursor in a sentence.
2. Click **Find citations**.
3. In the comment, read the papers that Sciribe found for each claim.
4. Click **Insert** to cite a paper, or **Dismiss** to remove it. **Insert all** and **Dismiss all** act on all papers in the comment.

Sciribe searches your references, Zotero and online sources. It leaves out retracted papers and papers it can't check. The AI judges if each paper supports the claim. For more, see [References and citations](guide:references-and-citations).

## Refine and cite in one step

1. Select the text.
2. Click **Refine & cite**.
3. Review the tracked change.
4. In the comment, click **Insert** for each paper to cite.

If you reject the rewrite, **Insert** puts the citation in the original sentence.

## Ask the AI

1. Select text, or put the cursor in the text.
2. Choose **AI → Ask** (⌘J; Windows/Linux: Ctrl+J), or click **Ask** on the AI bar.
3. Type your request. Press Enter.

If you ask a question, the answer shows in the AI tab. If you ask for a change, the change shows as a tracked change. With no selection, the AI inserts new text at the cursor. If you ask for papers, Sciribe uses Find citations or Refine & cite.

You can name other parts of the paper in your request, such as "the introduction". The AI then reads those parts too.

## Suggest a title, abstract or keywords

1. Write the introduction first. It needs at least 100 words.
2. Choose **AI → Suggest title**, **Suggest abstract** or **Suggest keywords**. You can also click ✦ on the field.
3. Review the suggestion. To get another suggestion, click ↻.

For an abstract, the paper also needs one more section with text. Sciribe suggests an abstract only when the abstract is empty.

## Accept or reject AI changes

AI changes show as tracked changes, marked **Changed by the AI**. The cursor goes to the change and its card opens.

- Click ✓ to accept the change, or ✕ to reject it.
- Or right-click the change and choose **Accept change** or **Reject change**.
- To decide all changes at once, choose **Review → Accept all changes** or **Review → Reject all changes**.

The status bar shows how many changes are pending. For more, see [Track changes and comments](guide:track-changes-and-comments).

## Apply AI changes without review

1. Open **Settings → AI**.
2. Turn on **Apply AI edits directly**.

Sciribe then applies AI changes at once. While Track changes is on, Sciribe still tracks AI changes. One Undo takes back an AI change.

## Use the AI on figures, tables and equations

Figures, tables, charts, equations, algorithms and theorems in a selection go to the AI too.

- To explain a block, select it and click **Explain** or **Ask**.
- To write text about a block, put the cursor where the text goes and use **Ask**.

The AI can't change a figure, table or equation.

## See the AI history

1. Choose **AI → AI history**. The History tab opens.
2. Click **Show** to find an action's change in the text. Click **Reject** to reject its changes that are still pending.

The History tab lists every AI action on this paper, newest first, and what happened to it. Sciribe saves the history with the paper. To stop this, clear **Save the AI history with this paper**. Sciribe never saves the text of the answers.
