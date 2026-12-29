"""The AI providers Sciribe knows (PLAN.md §8.1): their names and where to get a key.
A provider can be chosen once its adapter is registered in PROVIDERS."""

from __future__ import annotations

from dataclasses import dataclass

from sciribe.core.text import tx


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str  # as the user knows it
    local: bool  # the text stays on this computer
    key_page: str = ""  # where to create an API key; "" for a local provider
    note: str = ""
    billing_page: str = ""  # where to add credit or a payment method
    pricing_page: str = ""  # the provider's own API prices (no estimates of ours)
    later: str = ""  # shown but not offered yet, saying why (Mistral: the next version)

    @property
    def company(self) -> str:
        """The name without the product: "OpenAI" for "OpenAI (ChatGPT)"."""
        return self.name.split(" (")[0]


# The pages were checked live on 2026-12-13; billing pages need the user signed in.
CATALOG: tuple[ProviderInfo, ...] = (
    ProviderInfo("ollama", "Ollama", True, note=tx("providers.on_this_computer")),
    ProviderInfo(
        "openai",
        "OpenAI (ChatGPT)",
        False,
        "https://platform.openai.com/api-keys",
        tx("providers.openai_note"),
        billing_page="https://platform.openai.com/settings/organization/billing/overview",
        pricing_page="https://developers.openai.com/api/docs/pricing",
    ),
    ProviderInfo(
        "anthropic",
        "Anthropic (Claude)",
        False,
        "https://platform.claude.com/settings/keys",
        tx("providers.anthropic_note"),
        billing_page="https://platform.claude.com/settings/billing",
        pricing_page="https://platform.claude.com/docs/en/about-claude/pricing",
    ),
    ProviderInfo(
        "gemini",
        "Google (Gemini)",
        False,
        "https://aistudio.google.com/app/apikey",
        tx("providers.gemini_note"),
        billing_page="https://aistudio.google.com/docs/billing",
        pricing_page="https://aistudio.google.com/docs/pricing",
    ),
    ProviderInfo(
        "mistral",
        "Mistral",
        False,
        "https://console.mistral.ai/api-keys",
        tx("providers.mistral_note"),
        billing_page="https://console.mistral.ai/billing",
        pricing_page="https://docs.mistral.ai/inference/pricing",
        later=tx("providers.mistral_later"),
    ),
    ProviderInfo(
        "xai",
        "xAI (Grok)",
        False,
        "https://console.x.ai",
        tx("providers.xai_note"),
        billing_page="https://console.x.ai",
        pricing_page="https://docs.grok.com/docs/models",
    ),
)

BY_KEY = {p.key: p for p in CATALOG}
# The label a provider not offered yet carries in a list, which greys it there.
LATER = " · next version"
