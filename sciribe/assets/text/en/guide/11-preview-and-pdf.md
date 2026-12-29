# Preview and PDF

The preview shows your paper as the PDF will look, with the template's layout. This chapter tells you how to use the preview and how to fix problems that it shows.

## Use the preview

The preview is in the side panel, in the **Preview** tab. It updates about a second after you stop typing. You don't need to save first.

- To make the panel larger, click **Expand preview**. To make it smaller, click **Minimize preview**. A minimized panel is a strip on the right.
- To change the width, drag the divider between the text and the panel.
- To open the preview in its own window, choose **View → Preview in its own window**.
- To show or hide the panel, choose **View → Toggle preview**.

To set how the preview opens in a new window, open **Settings → Editor & preview → Preview when a window opens**.

## Zoom the preview

Use the bar under the pages:

- Click **−** or **+** to zoom out or in.
- Click the percentage to show the real size (100%).
- Click **Fit width** to make the pages as wide as the panel.
- Click **Whole page** to show a whole page.

You can also pinch on the trackpad, or hold ⌘ (Windows/Linux: Ctrl) and scroll.

## Show pending changes in the preview

The **Show pending changes** box is above the pages.

- When it is ticked, the preview shows pending changes as if you accepted them, and marks them. Click a mark to find the change in the text.
- When it is clear, the preview shows the text without the pending changes.

The PDF and LaTeX exports follow this box.

## Go between the text and the preview

- To find the cursor's place in the preview, choose **View → Show in PDF** (⇧⌘J; Windows/Linux: Ctrl+Shift+J), or right-click and choose **Show in PDF**.
- To find a place in the text, hold ⌘ (Windows/Linux: Ctrl) and click the place in the preview.

## Read the page count

The status bar shows the number of pages in the latest preview. Until the first preview is ready, it shows "– pages".

You can set a page limit in the template dialog, under **Limits**. The preview then marks the last page allowed in yellow and the pages over the limit in red. The page count in the status bar turns red when the paper is over the limit.

## See the page breaks in the text

In the Word view, lines such as "Page 2 of 8" show where each PDF page starts. They come from the latest preview. They update when the next preview is ready.

## Fix a problem in the preview

When Sciribe can't make the preview, a red box shows above the pages. It tells you the problem and gives buttons to fix it. Sciribe still shows the last good preview.

- **Show** goes to the block that Sciribe can't print. Sciribe leaves the block out of the PDF until you fix it.
- **Undo the last change** takes back the change that stopped the preview.
- **Use the template's preamble again** removes your changes to the preamble.
- **Change template** opens the template dialog.
- **Details** shows the compile log.

A grey line lists citations that are not in the references and cross-references without a target. Click ▸ to see them.

## Fix a block with AI

If a LaTeX block that you wrote doesn't print, Sciribe can ask the AI to fix it.

1. In the red box, click **Fix with AI**.
2. Sciribe opens the LaTeX view and sends the block and the error to the AI.
3. Review the tracked change.

Sciribe uses the fix only if the paper then compiles. If the AI can't fix the block, Sciribe changes nothing.
