"""The selection's blocks described for the AI, and pictures sent to models that see
them (Phase 5 step 6a-1b)."""

import asyncio
import json

import httpx

from sciribe.core.ai.blocks import MAX_CHARS, describe
from sciribe.core.ai.context import PaperContext
from sciribe.core.ai.providers import (
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAIProvider,
)
from sciribe.core.ai.providers.base import Picture
from sciribe.core.document.charts import Chart
from sciribe.core.document.model import Asset

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
CHART = Chart.from_json(
    {
        "kind": "bar",
        "columns": ["Model", "Accuracy"],
        "rows": [["BERT", "0.91"], ["Ours", "0.95"]],
        "series": [1],
        "y_label": "Score",
    }
)
ASSETS = {
    "a1": Asset("a1", "chart.pdf", b"%PDF-", "application/pdf", chart=CHART.to_json()),
    "a2": Asset("a2", "photo.png", PNG, "image/png"),
}


def test_a_chart_is_described_by_its_data() -> None:
    blocks = [{"kind": "figure", "label": "Fig. 1", "caption": "Accuracy", "asset": "a1/chart.pdf"}]
    out = describe(blocks, ASSETS, seen={"image/png", "application/pdf"})
    assert "Fig. 1: a bar chart" in out.text and "Caption: Accuracy" in out.text
    assert "X axis: Model\n" in out.text and "Y axis: Score; drawn: Accuracy" in out.text
    assert "BERT | 0.91" in out.text
    assert out.pictures == []  # the data says more than its picture


def test_an_image_is_sent_only_to_a_model_that_sees_it() -> None:
    blocks = [{"kind": "figure", "label": "Fig. 2", "caption": "", "asset": "a2/photo.png"}]
    seeing = describe(blocks, ASSETS, seen={"image/png"})
    assert seeing.pictures == [Picture("image/png", PNG, "Fig. 2")]
    assert "The picture is attached." in seeing.text
    blind = describe(blocks, ASSETS)
    assert blind.pictures == [] and "only the caption is known" in blind.text


def test_tables_equations_algorithms_theorems_and_latex() -> None:
    blocks = [
        {
            "kind": "table",
            "label": "Table I",
            "caption": "Results",
            "rows": [["a", "b"], ["1", "2"]],
        },
        {"kind": "equation", "label": "(1)", "source": "E = mc^2"},
        {"kind": "algorithm", "label": "Algorithm 1", "source": "\\begin{algorithm}…"},
        {"kind": "statement", "label": "Theorem 1", "name": "Primes", "text": "Every n…"},
        {"kind": "equation", "label": "", "source": "x"},
        "nonsense",
    ]
    text = describe(blocks, {}).text
    assert (
        "Table I: a table, caption: Results\nCells (rows; | between cells):\na | b\n1 | 2" in text
    )
    assert "Equation (1):\nE = mc^2" in text and "An equation:\nx" in text
    assert "Algorithm 1 (pseudocode, LaTeX):" in text and "Theorem 1 (Primes):\nEvery n…" in text
    long = [{"kind": "equation", "label": "(1)", "source": "x" * (MAX_CHARS + 50)}]
    assert len(describe(long, {}).text) <= MAX_CHARS + 40


def test_the_latex_views_figures_are_found_by_their_files() -> None:
    latex = "\\begin{figure}\n\\includegraphics[width=\\columnwidth]{assets/a1/chart.pdf}\n"
    assert "a bar chart" in describe([], ASSETS, latex=latex).text


def test_the_blocks_go_last_in_the_context() -> None:
    rendered = PaperContext(title="T", blocks="Fig. 1: …").render()
    assert rendered.endswith("are not selected:\nFig. 1: …")


def sent_by(cls, mime: str, **kw) -> dict:
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, content="", headers={"content-type": "text/event-stream"})

    provider = cls(transport=httpx.MockTransport(handler), **kw)

    async def go():
        return [c async for c in provider.stream("s", "u", pictures=[Picture(mime, PNG)])]

    asyncio.run(go())
    return sent


def test_each_service_is_sent_pictures_in_its_own_form() -> None:
    claude = sent_by(AnthropicProvider, "image/png", api_key="k", model="m")
    content = claude["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png"
    assert content[-1] == {"type": "text", "text": "u"}
    pdf = sent_by(AnthropicProvider, "application/pdf", api_key="k", model="m")
    assert pdf["messages"][0]["content"][0]["type"] == "document"
    gemini = sent_by(GeminiProvider, "image/png", api_key="k", model="m")
    parts = gemini["contents"][0]["parts"]
    assert parts[0]["inlineData"]["mimeType"] == "image/png" and parts[-1] == {"text": "u"}
    gpt = sent_by(OpenAIProvider, "image/png", api_key="k", model="gpt-4o")
    url = gpt["messages"][1]["content"][0]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    ollama = sent_by(OllamaProvider, "image/png", model="llava")
    assert ollama["messages"][1]["images"] and ollama["messages"][1]["content"] == "u"


def test_which_models_see_which_pictures() -> None:
    def sees(provider, mime):
        return asyncio.run(provider.sees(mime))

    assert sees(AnthropicProvider(api_key="k"), "application/pdf")
    assert sees(GeminiProvider(api_key="k"), "image/png")
    assert sees(OpenAIProvider(api_key="k", model="gpt-4o"), "image/png")
    assert not sees(OpenAIProvider(api_key="k", model="gpt-3.5-turbo"), "image/png")
    assert not sees(OpenAIProvider(api_key="k", model="gpt-4o"), "application/pdf")

    def tags(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "llava:latest", "capabilities": ["completion", "vision"]},
                    {"name": "qwen2.5:7b", "capabilities": ["completion"]},
                ]
            },
        )

    transport = httpx.MockTransport(tags)
    assert sees(OllamaProvider(model="llava", transport=transport), "image/png")
    assert not sees(OllamaProvider(model="qwen2.5:7b", transport=transport), "image/png")
    assert not sees(OllamaProvider(model="llava", transport=transport), "application/pdf")
