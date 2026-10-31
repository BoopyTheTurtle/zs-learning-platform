"""Provider adapters. Vendor SDKs and vendor-specific details live here and nowhere else."""

from app.config import Settings
from app.providers.base import Provider
from app.providers.mock import MockProvider
from app.providers.openai_compatible import OpenAICompatibleProvider


def build_provider(settings: Settings) -> Provider:
    if settings.provider == "mock":
        return MockProvider()
    if settings.provider == "openai_compatible":
        return OpenAICompatibleProvider(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout_s=settings.request_timeout_s,
            stream=settings.stream_upstream,
        )
    raise ValueError(f"unknown provider: {settings.provider}")
