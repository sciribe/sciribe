# Settings and privacy

This chapter tells you what you can set in Settings, what leaves your computer and where Sciribe keeps your data.

## Open Settings

Choose **File → Settings** (⌘,; Windows/Linux: Ctrl+,), or click the gear at the right of the menu bar.

Changes apply at once. To set a value back to the default, click **Reset** next to it.

## Know the settings

- **General:** the language, spellcheck and view for new papers, and your name for tracked changes.
- **Saving:** AutoSave, the time before AutoSave saves, the folder for new papers and how often Sciribe keeps a recovery copy.
- **Editor & preview:** how the preview opens in a new window.
- **AI:** the provider, the model, Thinking, Apply AI edits directly and your API keys. See [Set up AI](guide:set-up-ai).
- **Ollama:** the status and address of Ollama, and when Sciribe starts and stops it.
- **Reference search:** the services that Sciribe searches, and your OpenAlex key.
- **Plugins:** Zotero.
- **Keyboard shortcuts:** see [Change a keyboard shortcut](guide:write#change-a-keyboard-shortcut).
- **Privacy:** statistics, the privacy notice and the settings folder.

## Set your name

1. Open **Settings → General**.
2. Type your full name in **Your name**.

Sciribe writes your name into your tracked changes and comments, so that co-authors see whose they are. Without a name, Track changes turns off. Your name is kept on this computer only.

## Know what leaves your computer

- **AI requests** go only to the provider that you chose. A model on this computer keeps your text on the computer.
- **Reference searches** send search words or IDs to doi.org, Crossref, NCBI and the services that you turn on in Settings → Reference search. They never send your paper.
- **LaTeX packages** download once, at the first preview or export.
- **Registration and statistics** go to sciribe.org only if you turn them on.

Sciribe checks if the computer is online with an empty request. It sends no usage data unless you turn on statistics.

## Turn statistics on or off

1. Open **Settings → Privacy**.
2. Turn **Anonymous statistics** on or off.

Statistics tell us which features you use. They never contain your text, files or name. To see exactly what Sciribe sends, click **Show what Sciribe sends**. Sciribe sends statistics at most once a day.

## Know where Sciribe keeps your data

- **API keys and the OpenAlex key:** in the computer's keychain (Keychain on a Mac, Credential Manager on Windows, the Secret Service on Linux). Never in a file.
- **Settings, versions and recovery copies:** in Sciribe's folder. On a Mac, this is ~/Library/Application Support/Sciribe. On Windows, it is %APPDATA%\Sciribe. On Linux, it is ~/.config/sciribe. To open it, open **Settings → Privacy → Settings files** and click **Show in Finder**, **Show in File Explorer** or **Show in folder**.
- **The log:** in the logs folder of Sciribe's folder. Sciribe removes keys from the log.

## Report a problem

1. Note what you did and what happened.
2. Find the log in the logs folder of Sciribe's folder.
3. Write to [hello@sciribe.org](mailto:hello@sciribe.org) and attach the log.

## Support Sciribe

Sciribe is free. To support it, choose **Help → Support Sciribe** and click **Buy us a coffee**.
