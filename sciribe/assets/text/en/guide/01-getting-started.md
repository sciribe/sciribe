# Getting started

This chapter tells you how to install Sciribe, start it the first time and find your way around the window.

Each shortcut shows the Mac keys first, then the Windows and Linux keys. ⌘ is Command, ⌥ is Option and ⇧ is Shift.

## Install Sciribe on a Mac

Sciribe needs macOS 13 or later. It runs on Apple Silicon and Intel Macs.

1. Download the Mac image for your Mac from [sciribe.org](https://sciribe.org).
2. Open the image and drag **Sciribe** into **Applications**.
3. Double-click Sciribe. macOS says that it can't check the app, because the app is not signed yet. Click **Done**.
4. Open **System Settings → Privacy & Security**. Find "Sciribe was blocked" and click **Open Anyway**. Enter your password.
5. After this, Sciribe opens normally.

To remove Sciribe, move the app to the Bin. Your settings are in ~/Library/Application Support/Sciribe.

## Install Sciribe on Windows

Sciribe needs Windows 10 (version 1809) or later, on a 64-bit computer.

1. Download the Windows installer from [sciribe.org](https://sciribe.org).
2. Run the installer. By default, it installs Sciribe for you only. It adds Microsoft Edge WebView2 if your computer doesn't have it.
3. Start Sciribe from the Start menu.

## Install Sciribe on Linux

Sciribe has a .deb package for Debian-based systems, such as Debian and Ubuntu. It has an .rpm package for Red Hat-based systems, such as Red Hat Enterprise Linux and Fedora.

1. Download the package for your system from [sciribe.org](https://sciribe.org): .deb for Debian-based systems, .rpm for Red Hat-based systems.
2. Install it:
   - Debian or Ubuntu: open the file with your software installer, or run `sudo apt install ./` followed by the file name.
   - Red Hat or Fedora: open the file with your software installer, or run `sudo dnf install ./` followed by the file name.
3. Start Sciribe from your applications menu.

Sciribe keeps API keys in the Secret Service, such as GNOME Keyring or KWallet. Your settings are in ~/.config/sciribe.

## If your browser or computer warns you

Sciribe is new and not signed yet. So your browser or computer can warn you about the download or the first start. The words on the buttons differ between versions.

- **Edge:** the download says that the file isn't commonly downloaded, and offers **Delete**. Open the **⋯** menu, choose **Keep**, then choose **Keep anyway**.
- **Chrome:** the download says that the file isn't commonly downloaded. Choose **Keep**.
- **Windows, at the first start:** "Windows protected your PC" shows. Click **More info**, then **Run anyway**.
- **Mac, at the first start:** macOS says that it can't check the app. See [Install Sciribe on a Mac](guide:getting-started#install-sciribe-on-a-mac).

Download Sciribe only from [sciribe.org](https://sciribe.org) or its download page on GitHub.

## About the PDF compiler

Sciribe includes its own PDF compiler. The first preview or export can need the internet once, to download LaTeX packages.

## Start Sciribe the first time

1. Read the terms. Click **Accept** to continue. **Decline** closes Sciribe.
2. If Sciribe closed unexpectedly before, it offers to restore your unsaved changes. Click **Restore**, **Discard all** or **Later**.
3. The AI setup opens. Set up AI now (see [Set up AI](guide:set-up-ai)), or click **Set up AI later**.
4. Sciribe offers a short tour. Click **Take the tour**, or click **Not now**. See [Take the tour](guide:getting-started#take-the-tour).

Sciribe asks you to accept the terms again only when the terms change. To read them again, choose **Help → Licence**.

## Register (optional)

Sciribe works the same without registration.

1. Choose **Help → Register**. Sciribe also offers this once, after your first export.
2. Type your e-mail. Your name, field of work and country are optional.
3. To get an e-mail when a new version is out, tick **E-mail me when a new version is out**. Sciribe sends you a link to confirm this.
4. Click **Register**.

If the e-mail is already registered on another computer, Sciribe sends a link to that address. Open the link to add this computer. The link works for 7 days.

To change or remove your registration, choose **Help → Register** again. Then click **Change** or **Remove**.

## Make a new paper

1. Choose **File → New** (⌘N; Windows/Linux: Ctrl+N). A new window opens.
2. Start typing in the Word view.

A new paper uses the template for new papers. At first, this is **Document** (A4). To use another template for new papers, open the template dialog and click **Use for new papers**. See [Templates](guide:templates).

AutoSave doesn't save a paper until you give it a name. Choose **File → Save** (⌘S; Windows/Linux: Ctrl+S) to name it.

## Open a paper

1. Choose **File → Open** (⌘O; Windows/Linux: Ctrl+O).
2. Choose a .sciribe file and click **Open**.

If the current window is empty, the paper opens there. Otherwise, it opens in a new window.

To open a paper that you used before, choose **File → Open recent**. To open a LaTeX or Word file, see [Import and export](guide:import-and-export).

## Know the window

- **Menu bar:** File, Edit, Insert, Format, View, References, Review, AI and Help. The gear at the right opens Settings.
- **Toolbar:** text styles, formatting, lists and the buttons that insert images, tables, equations, citations, cross-references and footnotes. When the window is narrow, some buttons move under **More** (⋯).
- **AI model button** (right side of the toolbar): shows the model you use. Click it to change the model.
- **Word | LaTeX switch** (right side of the toolbar): changes the view (⌘/; Windows/Linux: Ctrl+/). See [The LaTeX view](guide:the-latex-view).
- **Template bar** (above the text): shows the template. Click **Change** to open the template dialog.
- **Outline** (left): lists the headings. Click a heading to go there.
- **Side panel** (right): the tabs **Preview**, **AI**, **References**, **Assets** and **History**. **Lit review** shows while a literature review is open.
- **Status bar** (bottom): the save status, AutoSave, the paper's language, the word and page counts, pending changes and comments. On the right, it shows the AI model and where your text goes.

Right-click in the text for spelling suggestions, Cut, Copy and Paste, Accept change and Reject change, Ask and New comment.

## Take the tour

The tour shows the main parts of the window in 9 steps. It uses a sample paper.

1. Choose **Help → Take the tour**.
2. Read each step. Click **Next**, or press →. Click **Back**, or press ←.
3. To stop, click **Skip**, or press Esc.

The sample paper opens in the window if the window has an empty new paper. Otherwise, it opens in a new window. When the tour ends, the sample paper closes and you go back to where you started. Sciribe does not keep your changes to the sample paper.

## Find a command

1. Choose **Help → Command palette** (⇧⌘P; Windows/Linux: Ctrl+Shift+P).
2. Type part of the command's name.
3. Press Enter, or click the command.

The palette lists every menu command with its shortcut.
