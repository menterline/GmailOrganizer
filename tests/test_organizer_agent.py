from app.ai_client import AIEmailMetadata, LabelProposal
from app.gmail_client import GmailMessageMetadata
from app.organizer_agent import propose_organization


class FakeAIClient:
    def propose_labels(self, messages):
        assert isinstance(messages[0], AIEmailMetadata)
        assert messages[0].subject == "Invoice attached"
        assert "body" not in messages[0].headers
        assert "snippet" not in messages[0].headers
        return [
            LabelProposal(
                message_id=messages[0].message_id,
                proposed_labels=["Finance", "Needs Review"],
                confidence=0.88,
                reason="Looks like a billing-related message.",
                archive=True,
            )
        ]


def test_organizer_agent_sends_metadata_only_to_ai_client():
    proposals = propose_organization(
        FakeAIClient(),
        [
            GmailMessageMetadata(
                id="m1",
                thread_id="t1",
                label_ids=["INBOX"],
                internal_date=None,
                headers={
                    "from": "billing@example.com",
                    "subject": "Invoice attached",
                    "date": "Fri, 19 Jun 2026 09:00:00 -0400",
                },
            )
        ],
    )

    assert proposals[0].message_id == "m1"
    assert proposals[0].proposed_labels == ["Finance", "Needs Review"]
    assert proposals[0].archive is False


def test_organizer_agent_adds_needs_review_to_low_confidence_proposals():
    class LowConfidenceAIClient:
        def propose_labels(self, messages):
            return [
                LabelProposal(
                    message_id="m1",
                    proposed_labels=["Newsletters"],
                    confidence=0.45,
                    reason="Unclear sender.",
                    archive=False,
                )
            ]

    proposals = propose_organization(
        LowConfidenceAIClient(),
        [
            GmailMessageMetadata(
                id="m1",
                thread_id="t1",
                label_ids=["INBOX"],
                internal_date=None,
                headers={"subject": "Weekly update"},
            )
        ],
    )

    assert proposals[0].proposed_labels == ["Newsletters", "Needs Review"]
