from dataclasses import dataclass
from typing import Any

import httpx

from app.gmail_auth import OAuthToken

GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


@dataclass(frozen=True)
class GoogleProfile:
    email: str
    name: str = ""
    picture_url: str = ""


class GoogleProfileClient:
    def fetch_profile(self, token: OAuthToken) -> GoogleProfile:
        response = httpx.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"{token.token_type} {token.access_token}"},
            timeout=10,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return GoogleProfile(
            email=str(payload.get("email", "")),
            name=str(payload.get("name", "")),
            picture_url=str(payload.get("picture", "")),
        )


google_profile_client = GoogleProfileClient()
