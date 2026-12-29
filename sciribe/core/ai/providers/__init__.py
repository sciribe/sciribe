"""AI providers (PLAN.md §11.2), registered by key; each is a class the AI service
creates and configures from Settings."""

from sciribe.core.registry import Registry

from .anthropic import AnthropicProvider
from .base import (
    AIProvider,
    BadAnswer,
    Chunk,
    KeyMissing,
    KeyRefused,
    ModelMissing,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    Reply,
    Usage,
)
from .gemini import GeminiProvider
from .ollama import OllamaError, OllamaProvider
from .openai_compat import MistralProvider, OpenAIProvider, XAIProvider

PROVIDERS: Registry[type[AIProvider]] = Registry("AI provider")
PROVIDERS.register("ollama", OllamaProvider)
for _cloud in (OpenAIProvider, AnthropicProvider, GeminiProvider, MistralProvider, XAIProvider):
    PROVIDERS.register(_cloud.key, _cloud)

__all__ = [
    "PROVIDERS",
    "AIProvider",
    "AnthropicProvider",
    "BadAnswer",
    "Chunk",
    "GeminiProvider",
    "KeyMissing",
    "KeyRefused",
    "MistralProvider",
    "ModelMissing",
    "OllamaError",
    "OllamaProvider",
    "OpenAIProvider",
    "ProviderError",
    "ProviderTimeout",
    "ProviderUnavailable",
    "Reply",
    "Usage",
    "XAIProvider",
]
