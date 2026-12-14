"""Gmail batch metadata (app/core/gmail_metadata.py): one HTTP request per 50 messages, in order, errors raised."""
from __future__ import annotations

import pytest

from app.core import gmail_metadata
from app.core.gmail_metadata import get_metadata


class FakeBatch:
    """Records what a real BatchHttpRequest would send and answers each request through the callback."""

    def __init__(self, service, callback):
        self.service, self.callback, self.items = service, callback, []

    def add(self, request, request_id):
        self.items.append((request, request_id))

    def execute(self):
        self.service.http_calls += 1
        for request, request_id in self.items:
            if request["id"] in self.service.failing:
                self.callback(request_id, None, RuntimeError(f"404 {request['id']}"))
            else:
                self.callback(request_id, {"id": request["id"], "headers": request["metadataHeaders"]}, None)


class FakeService:
    def __init__(self, failing=()):
        self.http_calls, self.failing = 0, set(failing)

    def new_batch_http_request(self, callback):
        return FakeBatch(self, callback)

    def users(self):
        return self

    def messages(self):
        return self

    def get(self, userId, id, format, metadataHeaders):  # noqa: A002 - Gmail's own argument name
        assert (userId, format) == ("me", "metadata")
        return {"id": id, "metadataHeaders": metadataHeaders}


def test_one_request_per_batch_in_order_without_duplicates(monkeypatch):
    monkeypatch.setattr(gmail_metadata, "BATCH_SIZE", 2)
    service = FakeService()
    found = get_metadata(service, ["a", "b", "a", "c"], ["From", "Subject"])
    assert [m["id"] for m in found] == ["a", "b", "c"]
    assert found[0]["headers"] == ["From", "Subject"]
    assert service.http_calls == 2  # 3 messages in batches of 2


def test_no_ids_means_no_request():
    service = FakeService()
    assert get_metadata(service, [], ["From"]) == []
    assert service.http_calls == 0


def test_a_failed_message_is_raised_like_a_single_get():
    with pytest.raises(RuntimeError, match="404 b"):
        get_metadata(FakeService(failing={"b"}), ["a", "b"], ["From"])
