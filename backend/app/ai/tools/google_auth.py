"""Loads a user's Google OAuth credentials from `token_store()` (SPEC-P5.1: keychain on desktop, user_tokens on a server)."""
import json
import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.core import config
from app.core.google_tokens import TokenStoreUnavailable, token_store

# Only for local development: lets `local_test_user` use a token.json made by scripts/generate_token.py.
LOCAL_TEST_USER = "local_test_user"


class GoogleNotConnected(Exception):
    pass


def get_credentials(user_id: str) -> Credentials:
    store = token_store()
    try:
        info = store.load(user_id)
    except TokenStoreUnavailable as e:
        raise GoogleNotConnected(str(e)) from e
    if info is None:
        if user_id == LOCAL_TEST_USER and os.path.exists("token.json"):
            creds = Credentials.from_authorized_user_file("token.json", config.GOOGLE_SCOPES)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open("token.json", "w") as token_file:
                    token_file.write(creds.to_json())
            return creds
        raise GoogleNotConnected(
            "Google account is not connected. Ask the user to click 'Connect Google' in the dashboard."
        )

    # scopes=None keeps the scopes this token was granted: refreshing with a different
    # scope list than the stored one can fail for accounts connected before a scope change.
    creds = Credentials.from_authorized_user_info(info)
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as e:
            raise GoogleNotConnected(f"Failed to refresh Google credentials, please reconnect: {e}") from e
        store.save(user_id, json.loads(creds.to_json()))
    return creds


def gmail_service(user_id: str):
    return build("gmail", "v1", credentials=get_credentials(user_id), cache_discovery=False)


def calendar_service(user_id: str):
    return build("calendar", "v3", credentials=get_credentials(user_id), cache_discovery=False)


def is_connected(user_id: str) -> bool:
    try:
        return token_store().exists(user_id)
    except TokenStoreUnavailable:
        return False


def user_id_from(config_obj) -> str:
    """Tools receive the authenticated user id through RunnableConfig (set in routers/chat.py)."""
    user_id = (config_obj or {}).get("configurable", {}).get("user_id")
    if not user_id:
        raise GoogleNotConnected("No authenticated user for this request.")
    return str(user_id)
