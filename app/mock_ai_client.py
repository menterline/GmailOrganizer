import random

from app.ai_client import AIEmailMetadata, LabelProposal

MOCK_LABELS = [
    "Accounts",
    "Calendar",
    "Finance",
    "Newsletters",
    "Personal",
    "Receipts",
    "Shipping",
    "Travel",
    "Work",
]


class MockAIClient:
    def propose_labels(self, messages: list[AIEmailMetadata]) -> list[LabelProposal]:
        return [
            self._proposal_for(message)
            for message in messages
        ]

    def _proposal_for(self, message: AIEmailMetadata) -> LabelProposal:
        rng = random.Random(message.message_id)
        label_count = rng.choice([1, 1, 1, 2])
        labels = rng.sample(MOCK_LABELS, k=label_count)
        confidence = rng.choice([0.62, 0.74, 0.81, 0.88, 0.94])
        return LabelProposal(
            message_id=message.message_id,
            proposed_labels=labels,
            confidence=confidence,
            reason="Mock label assigned locally without calling an AI provider.",
            archive=False,
        )
