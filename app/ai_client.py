from dataclasses import dataclass
from typing import Protocol

from app.config import Settings
from app.gmail_client import GmailMessageMetadata


@dataclass(frozen=True)
class AIEmailMetadata:
    message_id: str
    sender: str
    subject: str
    sent_at: str
    label_ids: list[str]
    headers: dict[str, str]


@dataclass(frozen=True)
class LabelProposal:
    message_id: str
    proposed_labels: list[str]
    confidence: float
    reason: str
    archive: bool = False


class AIClientError(Exception):
    pass


class AIClient(Protocol):
    def propose_labels(self, messages: list[AIEmailMetadata]) -> list[LabelProposal]:
        pass


def metadata_for_ai(message: GmailMessageMetadata) -> AIEmailMetadata:
    return AIEmailMetadata(
        message_id=message.id,
        sender=message.sender,
        subject=message.subject,
        sent_at=message.sent_at,
        label_ids=message.label_ids,
        headers=message.headers,
    )


def build_ai_client(settings: Settings) -> AIClient:
    if settings.use_mock_labeler or settings.ai_provider == "mock":
        from app.mock_ai_client import MockAIClient

        return MockAIClient()

    if settings.ai_provider != "anthropic":
        raise AIClientError(f"Unsupported AI provider: {settings.ai_provider}.")
    if not settings.anthropic_api_key:
        raise AIClientError("ANTHROPIC_API_KEY is missing from .local-env.")

    from app.anthropic_client import StrandsAnthropicAIClient

    return StrandsAnthropicAIClient(
        api_key=settings.anthropic_api_key,
        model=settings.anthropic_model,
    )
