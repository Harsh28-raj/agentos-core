"""Google tokens (SPEC-P5.1): keychain in desktop mode, encrypted rows on a server, migration between them."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core import google_tokens
from app.core.google_tokens import (
    MAX_KEYCHAIN_CHARS,
    DatabaseTokenStore,
    KeychainTokenStore,
    TokenStoreUnavailable,
    compact,
    keychain_key,
)
from app.db.models import UserToken
from app.platform import Unsupported

CLIENT = {"client_id": "cid", "client_secret": "csecret", "token_uri": "https://oauth2.googleapis.com/token"}
INFO = {"token": "access", "refresh_token": "refresh", "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
        "expiry": "2030-01-01T00:00:00Z", "client_id": "cid", "client_secret": "csecret", "universe_domain": "x"}


class Keychain:
    def __init__(self, *, available: bool = True) -> None:
        self.entries: dict[str, str] = {}
        self.available = available

    def _down(self):
        return Unsupported("keychain", "test", "locked")

    def get_secret(self, name):
        return self.entries.get(name) if self.available else self._down()

    def set_secret(self, name, value):
        if not self.available:
            return self._down()
        self.entries[name] = value
        return None

    def delete_secret(self, name):
        if not self.available:
            return self._down()
        self.entries.pop(name, None)
        return None


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    UserToken.__table__.create(engine)
    store = DatabaseTokenStore(sessionmaker(bind=engine), encrypt=lambda d: "enc:" + json.dumps(d),
                               decrypt=lambda s: json.loads(s.removeprefix("enc:")))
    yield store, sessionmaker(bind=engine)
    engine.dispose()


# --- database store (server mode) ---

def test_database_round_trip_encrypted_per_user(database):
    store, sessions = database
    store.save("1", INFO)
    store.save("1", {**INFO, "token": "new"})  # update, not a second row
    store.save("2", {"refresh_token": "other"})
    with sessions() as s:
        rows = s.query(UserToken).all()
        assert len(rows) == 2 and all(r.encrypted_data.startswith("enc:") for r in rows)
    assert store.load("1")["token"] == "new" and store.load("2") == {"refresh_token": "other"}
    assert store.exists("1") and not store.exists("3") and store.load("3") is None
    store.delete("1")
    assert not store.exists("1") and store.exists("2")


def test_database_not_configured():
    with pytest.raises(TokenStoreUnavailable):
        DatabaseTokenStore(None).load("1")


# --- keychain store (desktop mode) ---

def test_keychain_keeps_user_fields_only_and_merges_client_on_load():
    keychain = Keychain()
    store = KeychainTokenStore(keychain, CLIENT)
    store.save("7", INFO)
    stored = json.loads(keychain.entries[keychain_key("7")])
    assert set(stored) == {"token", "refresh_token", "scopes", "expiry"}  # no client secret in the entry
    loaded = store.load("7")
    assert loaded["refresh_token"] == "refresh" and loaded["client_secret"] == "csecret"
    assert store.exists("7") and not store.exists("8")
    assert store.load("8") is None


def test_keychain_entries_are_per_user():
    keychain = Keychain()
    store = KeychainTokenStore(keychain, CLIENT)
    store.save("1", {"refresh_token": "a"})
    store.save("2", {"refresh_token": "b"})
    assert store.load("1")["refresh_token"] == "a" and store.load("2")["refresh_token"] == "b"


def test_compact_drops_refreshable_fields_when_too_long():
    text = compact({**INFO, "token": "x" * MAX_KEYCHAIN_CHARS})
    assert len(text) <= MAX_KEYCHAIN_CHARS and "token\"" not in text.replace("refresh_token", "")
    assert json.loads(text)["refresh_token"] == "refresh"
    with pytest.raises(TokenStoreUnavailable):
        compact({"refresh_token": "r" * (MAX_KEYCHAIN_CHARS + 1)})


def test_keychain_unavailable_raises_without_values():
    store = KeychainTokenStore(Keychain(available=False), CLIENT)
    for call in (lambda: store.load("1"), lambda: store.save("1", INFO), lambda: store.delete("1")):
        with pytest.raises(TokenStoreUnavailable) as err:
            call()
        assert "refresh" not in str(err.value) and "access" not in str(err.value)


def test_damaged_entry_loads_as_not_connected():
    keychain = Keychain()
    keychain.entries[keychain_key("1")] = "{not json"
    assert KeychainTokenStore(keychain, CLIENT).load("1") is None


def test_database_row_migrates_once(database):
    legacy, _ = database
    legacy.save("1", INFO)
    keychain = Keychain()
    store = KeychainTokenStore(keychain, CLIENT, legacy=legacy)
    assert store.exists("1")  # a not-yet-migrated row still counts as connected
    loaded = store.load("1")
    assert loaded["refresh_token"] == "refresh" and loaded["client_id"] == "cid"
    assert keychain_key("1") in keychain.entries and not legacy.exists("1")


def test_migration_keeps_the_row_when_the_keychain_refuses(database):
    legacy, _ = database
    legacy.save("1", INFO)
    with pytest.raises(TokenStoreUnavailable):
        KeychainTokenStore(Keychain(available=False), CLIENT, legacy=legacy).load("1")
    assert legacy.exists("1")


def test_delete_removes_keychain_entry_and_row(database):
    legacy, _ = database
    legacy.save("1", INFO)
    keychain = Keychain()
    keychain.entries[keychain_key("1")] = compact(INFO)
    KeychainTokenStore(keychain, CLIENT, legacy=legacy).delete("1")
    assert keychain.entries == {} and not legacy.exists("1")


# --- wiring ---

def test_token_store_per_mode(monkeypatch):
    from app.core import config

    monkeypatch.setattr(config, "DESKTOP", False)
    assert isinstance(google_tokens.token_store(), DatabaseTokenStore)
    monkeypatch.setattr(config, "DESKTOP", True)
    assert isinstance(google_tokens.token_store(), KeychainTokenStore)


def test_get_credentials_saves_a_refreshed_token_through_the_store(monkeypatch):
    from app.ai.tools import google_auth

    keychain = Keychain()
    store = KeychainTokenStore(keychain, CLIENT)
    store.save("1", {**INFO, "expiry": "2000-01-01T00:00:00Z"})
    monkeypatch.setattr(google_auth, "token_store", lambda: store)

    def refresh(self, request):
        self.token = "fresh"
        self.expiry = __import__("datetime").datetime(2031, 1, 1)

    monkeypatch.setattr("google.oauth2.credentials.Credentials.refresh", refresh)
    creds = google_auth.get_credentials("1")
    assert creds.token == "fresh"
    assert json.loads(keychain.entries[keychain_key("1")])["token"] == "fresh"


def test_get_credentials_not_connected_and_unavailable(monkeypatch):
    from app.ai.tools import google_auth

    monkeypatch.setattr(google_auth, "token_store", lambda: KeychainTokenStore(Keychain(), CLIENT))
    with pytest.raises(google_auth.GoogleNotConnected, match="not connected"):
        google_auth.get_credentials("1")
    assert google_auth.is_connected("1") is False
    monkeypatch.setattr(google_auth, "token_store", lambda: KeychainTokenStore(Keychain(available=False), CLIENT))
    with pytest.raises(google_auth.GoogleNotConnected, match="keychain"):
        google_auth.get_credentials("1")


def test_disconnect_uses_the_store(client, make_user, monkeypatch):
    deleted = []
    monkeypatch.setattr("app.routers.integrations.token_store",
                        lambda: SimpleNamespace(delete=lambda uid: deleted.append(uid)))
    user = make_user()
    res = client.delete("/api/v1/integrations/google", headers=user["headers"])
    assert res.status_code == 200 and res.json() == {"connected": False} and deleted == [user["id"]]
