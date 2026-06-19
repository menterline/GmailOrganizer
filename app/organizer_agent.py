from app.ai_client import AIClient, LabelProposal, metadata_for_ai
from app.gmail_client import GmailMessageMetadata


def propose_organization(
    ai_client: AIClient,
    messages: list[GmailMessageMetadata],
) -> list[LabelProposal]:
    return [
        normalize_proposal(proposal)
        for proposal in ai_client.propose_labels(
            [metadata_for_ai(message) for message in messages],
        )
    ]


def normalize_proposal(proposal: LabelProposal) -> LabelProposal:
    labels = list(proposal.proposed_labels)
    if proposal.confidence < 0.6 and "Needs Review" not in labels:
        labels.append("Needs Review")
    return LabelProposal(
        message_id=proposal.message_id,
        proposed_labels=labels,
        confidence=proposal.confidence,
        reason=proposal.reason,
        archive=proposal.archive,
    )
