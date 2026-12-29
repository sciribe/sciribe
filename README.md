# Sciribe

Sciribe is a desktop editor for writing scientific papers with an AI assistant built in. It runs on Windows, macOS and Linux (Red Hat and Debian based).

- It works like Word / Google Docs, with a LaTeX view of the same document and a live PDF preview.
- AI help sits where you already look: the selection toolbar, the right-click menu, tracked changes and comments.
- Every AI edit is a tracked change you can accept or reject, and every citation is checked against a real bibliographic database.
- You choose the AI: a cloud model with your own API key, or a local model through Ollama.

**Status:** alpha. Download it, read the user guide and the FAQ at [sciribe.org](https://sciribe.org). To report a bug or help, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Development

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 20+ and [Tectonic](https://tectonic-typesetting.github.io/) (macOS: `brew install tectonic`). For local AI, [Ollama](https://ollama.com/); Sciribe suggests a model for your computer when you set up AI.

```sh
uv sync                                                  # Python environment and dev tools
(cd sciribe/ui/components && npm install && npm run build)   # build the editor components
uv run sciribe                                           # open the desktop window
uv run sciribe --browser                                 # or open it in the browser
uv run pytest                                            # run the tests
uv run ruff check .
uv run python scripts/measure_preview.py                 # preview compile times
```

Rebuild the components (`npm run build`) after changing anything in `sciribe/ui/components/src/`, then restart the app. The first preview downloads LaTeX packages once, which takes about a minute.

## AI output disclaimer

AI models can be wrong. Text that Sciribe's AI features suggest or write may contain factual errors, misread sources or wording that is not yours. You are responsible for checking everything before you submit or publish it, and for following your institution's and publisher's rules on AI use. Citations are verified against bibliographic databases to confirm the paper exists, but that does not prove the paper supports the claim it is attached to.

## Licence

Sciribe is source-available under the [PolyForm Shield License 1.0.0](LICENSE.md): free to use, but not to build a competing product or service. The software is provided as is, without any warranty or liability.

Contact: hello@sciribe.org
