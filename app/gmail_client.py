from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from app.gmail_auth import OAuthToken

GMAIL_API_URL = "https://gmail.googleapis.com/gmail/v1"
GMAIL_METADATA_SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
GMAIL_QUERY_SCOPES = {
    "https://mail.google.com/",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.readonly",
}


@dataclass(frozen=True)
class GmailProfile:
    email_address: str
    messages_total: int | None = None
    threads_total: int | None = None


@dataclass(frozen=True)
class GmailMessageRef:
    id: str
    thread_id: str | None = None


@dataclass(frozen=True)
class GmailSearchResult:
    messages: list[GmailMessageRef]
    result_size_estimate: int


@dataclass(frozen=True)
class GmailMessageMetadata:
    id: str
    thread_id: str | None
    label_ids: list[str]
    internal_date: int | None
    headers: dict[str, str]

    @property
    def sender(self) -> str:
        return self.headers.get("from", "")

    @property
    def subject(self) -> str:
        return self.headers.get("subject", "")

    @property
    def sent_at(self) -> str:
        return self.headers.get("date", "")


@dataclass(frozen=True)
class GmailLabel:
    id: str
    name: str
    type: str | None = None


class GmailClient:
    def _headers(self, token: OAuthToken) -> dict[str, str]:
        return {
            "Authorization": f"{token.token_type} {token.access_token}",
        }

    def fetch_unread_count(self, token: OAuthToken) -> int:
        response = httpx.get(
            f"{GMAIL_API_URL}/users/me/labels/UNREAD",
            headers=self._headers(token),
            params={"fields": "messagesUnread"},
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return int(payload.get("messagesUnread", 0))

    def fetch_profile(self, token: OAuthToken) -> GmailProfile:
        response = httpx.get(
            f"{GMAIL_API_URL}/users/me/profile",
            headers=self._headers(token),
            params={"fields": "emailAddress,messagesTotal,threadsTotal"},
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return GmailProfile(
            email_address=str(payload["emailAddress"]),
            messages_total=payload.get("messagesTotal"),
            threads_total=payload.get("threadsTotal"),
        )

    def fetch_labels(self, token: OAuthToken) -> list[GmailLabel]:
        response = httpx.get(
            f"{GMAIL_API_URL}/users/me/labels",
            headers=self._headers(token),
            params={"fields": "labels(id,name,type)"},
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return [
            GmailLabel(
                id=str(label["id"]),
                name=str(label["name"]),
                type=label.get("type"),
            )
            for label in payload.get("labels", [])
            if label.get("id") and label.get("name")
        ]

    def create_label(self, token: OAuthToken, name: str) -> GmailLabel:
        response = httpx.post(
            f"{GMAIL_API_URL}/users/me/labels",
            headers=self._headers(token),
            json={
                "name": name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            },
            params={"fields": "id,name,type"},
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return GmailLabel(
            id=str(payload["id"]),
            name=str(payload["name"]),
            type=payload.get("type"),
        )

    def batch_add_label(
        self,
        token: OAuthToken,
        *,
        message_ids: list[str],
        label_id: str,
    ) -> None:
        if not message_ids:
            return
        response = httpx.post(
            f"{GMAIL_API_URL}/users/me/messages/batchModify",
            headers=self._headers(token),
            json={
                "ids": message_ids,
                "addLabelIds": [label_id],
            },
            timeout=10,
        )
        response.raise_for_status()

    def search_messages(
        self,
        token: OAuthToken,
        *,
        query: str = "",
        label_ids: list[str] | None = None,
        after: date | None = None,
        before: date | None = None,
        max_results: int = 10,
    ) -> GmailSearchResult:
        messages: list[GmailMessageRef] = []
        next_page_token: str | None = None
        result_size_estimate = 0
        gmail_query = self._build_query(query=query, after=after, before=before)

        while len(messages) < max_results:
            page_size = min(500, max_results - len(messages))
            params: dict[str, object] = {
                "maxResults": page_size,
                "fields": "messages(id,threadId),nextPageToken,resultSizeEstimate",
            }
            if gmail_query and self._can_use_query(token):
                params["q"] = gmail_query
            if label_ids:
                params["labelIds"] = label_ids
            if next_page_token:
                params["pageToken"] = next_page_token

            response = httpx.get(
                f"{GMAIL_API_URL}/users/me/messages",
                headers=self._headers(token),
                params=params,
                timeout=10,
            )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            result_size_estimate = int(payload.get("resultSizeEstimate", result_size_estimate))
            messages.extend(
                GmailMessageRef(
                    id=str(message["id"]),
                    thread_id=message.get("threadId"),
                )
                for message in payload.get("messages", [])
            )
            next_page_token = payload.get("nextPageToken")
            if not next_page_token:
                break

        return GmailSearchResult(
            messages=messages,
            result_size_estimate=result_size_estimate,
        )

    def _build_query(
        self,
        *,
        query: str,
        after: date | None,
        before: date | None,
    ) -> str:
        parts = [query.strip()] if query.strip() else []
        if after:
            parts.append(f"after:{after:%Y/%m/%d}")
        if before:
            parts.append(f"before:{before:%Y/%m/%d}")
        return " ".join(parts)

    def _can_use_query(self, token: OAuthToken) -> bool:
        scopes = set((token.scope or "").split())
        if not scopes:
            return True
        return bool(scopes & GMAIL_QUERY_SCOPES) or GMAIL_METADATA_SCOPE not in scopes

    def fetch_message_metadata(
        self,
        token: OAuthToken,
        message_id: str,
    ) -> GmailMessageMetadata:
        response = httpx.get(
            f"{GMAIL_API_URL}/users/me/messages/{message_id}",
            headers=self._headers(token),
            params={
                "format": "metadata",
                "metadataHeaders": ["From", "To", "Subject", "Date"],
                "fields": "id,threadId,labelIds,internalDate,payload(headers(name,value))",
            },
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        headers = {
            str(header["name"]).lower(): str(header.get("value", ""))
            for header in payload.get("payload", {}).get("headers", [])
        }
        return GmailMessageMetadata(
            id=str(payload["id"]),
            thread_id=payload.get("threadId"),
            label_ids=list(payload.get("labelIds", [])),
            internal_date=int(payload["internalDate"]) if payload.get("internalDate") else None,
            headers=headers,
        )

    def fetch_messages_metadata(
        self,
        token: OAuthToken,
        message_ids: list[str],
    ) -> list[GmailMessageMetadata]:
        return [
            self.fetch_message_metadata(token, message_id)
            for message_id in message_ids
        ]


gmail_client = GmailClient()
