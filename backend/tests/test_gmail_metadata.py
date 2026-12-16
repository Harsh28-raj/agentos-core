"""Gmail batch metadata (app/core/gmail_metadata.py): batched, in order, rate limits retried, other errors raised."""
from __future__ import annotations

import pytest

from app.core import gmail_metadata
from app.core.gmail_metadata import get_metadata


class LimitedError(Exception):
    """Like googleapiclient's HttpError: the HTTP status is on `.resp.status`."""

    def __init__(self, status, text="Too many concurrent requests for user. rateLimitExceeded"):
        super().__init__(text)
        self.resp = type("Resp", (), {"status": status})()


class FakeBatch:
    """Records what a real BatchHttpRequest would send and answers each request through the callback."""

    def __init__(self, service, callback):
        self.service, self.callback, self.items = service, callback, []

    def add(self, request, request_id):
        self.items.append((request, request_id))

    def execute(self):
        self.service.http_calls += 1
        for request, request_id in self.items:
            limited = self.service.limited.get(request["id"], 0)
            if limited:
                self.service.limited[request["id"]] = limited - 1
                self.callback(request_id, None, LimitedError(429))
            elif request["id"] in self.service.failing:
                self.callback(request_id, None, RuntimeError(f"404 {request['id']}"))
            else:
                self.callback(request_id, {"id": request["id"], "headers": request["metadataHeaders"]}, None)


class FakeService:
    def __init__(self, failing=(), limited=None):
        self.http_calls, self.failing = 0, set(failing)
        self.limited = dict(limited or {})  # id -> how many more times Gmail answers 429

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


def test_only_rate_limited_messages_are_retried_after_a_pause():
    service, pauses = FakeService(limited={"b": 2}), []
    found = get_metadata(service, ["a", "b", "c"], ["From"], sleep=pauses.append)
    assert [m["id"] for m in found] == ["a", "b", "c"]
    assert pauses == [0.5, 1.0] and service.http_calls == 3  # the retries carry only "b"


def test_still_rate_limited_after_the_last_retry_is_raised():
    pauses = []
    with pytest.raises(LimitedError):
        get_metadata(FakeService(limited={"a": 99}), ["a"], ["From"], sleep=pauses.append)
    assert pauses == list(gmail_metadata.RETRY_DELAYS_S)


@pytest.mark.parametrize("error, limited", [
    (LimitedError(429), True), (LimitedError(403), True),
    (LimitedError(403, "insufficientPermissions"), False), (LimitedError(404, "notFound"), False),
    (RuntimeError("boom"), False),
])
def test_rate_limit_detection(error, limited):
    assert gmail_metadata.is_rate_limited(error) is limited
