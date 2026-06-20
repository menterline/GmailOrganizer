from pydantic import BaseModel, Field

from strands import Agent
from strands.models.anthropic import AnthropicModel

from app.ai_client import AIClientError, AIEmailMetadata, LabelProposal


ORGANIZER_PROMPT = """You organize Gmail inbox metadata.
Use only the metadata provided. Do not infer from message body or snippets.
Suggest practical labels for inbox zero workflows, such as Needs Reply, Finance,
Receipts, Travel, Newsletters, Accounts, Work, Personal, Calendar, Shipping, or
Needs Review. Suggest archive=true only when the message is likely informational
and not awaiting user action.
Return one concise label proposal for every message below.
"""


class OrganizerProposal(BaseModel):
    message_id: str = Field(description="The Gmail message id.")
    proposed_labels: list[str] = Field(description="One or more proposed Gmail labels.")
    confidence: float = Field(
        ge=0,
        le=1,
        description="Confidence from 0.0 to 1.0.",
    )
    reason: str = Field(description="Short metadata-only reason for the proposal.")
    archive: bool = Field(
        default=False,
        description="Whether the message can likely leave the inbox after labeling.",
    )


class OrganizerResponse(BaseModel):
    proposals: list[OrganizerProposal]


class StrandsAnthropicAIClient:
    def __init__(self, *, api_key: str, model: str) -> None:
        self.model = AnthropicModel(
            client_args={"api_key": api_key},
            max_tokens=8000,
            model_id=model,
            params={"temperature": 0},
        )
        self.agent = Agent(model=self.model)

    def propose_labels(self, messages: list[AIEmailMetadata]) -> list[LabelProposal]:
        if not messages:
            return []

        try:
            response = self.agent.structured_output(
                OrganizerResponse,
                self._build_prompt(messages),
            )
        except Exception as exc:
            raise AIClientError(f"Strands organizer request failed: {exc}") from exc

        return [
            LabelProposal(
                message_id=item.message_id,
                proposed_labels=item.proposed_labels,
                confidence=item.confidence,
                reason=item.reason,
                archive=item.archive,
            )
            for item in response.proposals
            if item.message_id
        ]

    def _build_prompt(self, messages: list[AIEmailMetadata]) -> str:
        lines = [ORGANIZER_PROMPT, "Messages:"]
        for message in messages:
            lines.append(
                "\n".join(
                    [
                        f"- message_id: {message.message_id}",
                        f"  sender: {message.sender}",
                        f"  subject: {message.subject}",
                        f"  sent_at: {message.sent_at}",
                        f"  label_ids: {', '.join(message.label_ids)}",
                        "  headers:",
                        *[
                            f"    {name}: {value}"
                            for name, value in sorted(message.headers.items())
                        ],
                    ]
                )
            )
        return "\n\n".join(lines)
