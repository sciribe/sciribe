# Contributing to Sciribe

Thank you for helping. Sciribe is in alpha, so bug reports help the most.

## Report a bug or ask for a feature

- Use the issue forms: **Bug report** or **Feature request**.
- Write one problem per issue.
- Give your Sciribe version (Help → About Sciribe) and your system: Windows, macOS or Linux (Red Hat or Debian based).
- Never paste API keys, your OpenAlex key or private text from your papers.

## Report a security problem

Don't open a public issue. Send an e-mail to hello@sciribe.org. See [SECURITY.md](SECURITY.md).

## Send a change

1. Open an issue first, so we can agree on the change before you write it.
2. Fork the repo and make a branch from `main`.
3. Set up the project as the [README](README.md#development) shows.
4. Keep the change small. Add a test for it in `tests/`.
5. Run the checks:

   ```sh
   uv run ruff check .
   uv run ruff format --check .
   uv run pytest
   ```

6. Open a pull request. Say what the change does and how you tested it.

## Notes in the code

Some comments name design notes (for example *PLAN.md §2.4*). These notes are kept private. The comment itself says what the code does.

## Write the user-facing text

- All text that users see is in `sciribe/assets/text/en.yaml`. Never hard-code it.
- Use short, active sentences with one idea each.
- When you name keyboard shortcuts, give the Mac keys and the Windows/Linux keys.

## Licence of your contribution

Sciribe is source-available under the [PolyForm Shield License 1.0.0](LICENSE.md). When you send a pull request, you agree that Quantile AS can use, change and distribute your contribution under the same licence or a later licence of Sciribe.
