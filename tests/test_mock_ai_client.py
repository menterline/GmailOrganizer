from app.ai_client import AIEmailMetadata
from app.config import Settings
from app.ai_client import build_ai_client
from app.mock_ai_client import MockAIClient


def test_build_ai_client_can_use_mock_labeler_without_api_key():
    client = build_ai_client(
        Settings(
            ai_provider="anthropic",
            use_mock_labeler=True,
            anthropic_api_key=None,
        )
    )

    assert isinstance(client, MockAIClient)


def test_mock_ai_client_returns_labels_for_messages():
    proposals = MockAIClient().propose_labels(
        [
            AIEmailMetadata(
                message_id="m1",
                sender="sender@example.com",
                subject="Hello",
                sent_at="",
                label_ids=["INBOX"],
                headers={},
            )
        ]
    )

    assert proposals[0].message_id == "m1"
    assert proposals[0].proposed_labels
    assert proposals[0].archive is False
