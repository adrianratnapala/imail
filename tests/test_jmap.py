import json

import httpx
import pytest

from imail.checkpoint import FetchCheckpoint
from imail.jmap import PREFERRED_GET_BATCH_SIZE, JMAPClient

SESSION = {
    "apiUrl": "https://jmap.example.test/api",
    "primaryAccounts": {"urn:ietf:params:jmap:mail": "u1"},
    "capabilities": {"urn:ietf:params:jmap:core": {"maxObjectsInGet": 500}},
}


def make_client(handler) -> JMAPClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return JMAPClient.connect(session_url="https://jmap.example.test/session", token="t", http=http)


def test_connect_reads_api_url_and_account_id():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SESSION)

    client = make_client(handler)

    assert client._api_url == SESSION["apiUrl"]
    assert client._account_id == "u1"


def mailbox_query_response(ids: list[str]) -> httpx.Response:
    return httpx.Response(200, json={"methodResponses": [["Mailbox/query", {"ids": ids}, "m"]]})


def test_query_label_resolves_mailbox_name_and_sends_inMailbox_filter():
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        body = request.read()
        bodies.append(body)
        method = json.loads(body)["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        return httpx.Response(
            200, json={"methodResponses": [["Email/query", {"ids": ["1", "2"]}, "q"]]}
        )

    client = make_client(handler)
    cursor = client.query_label(label="imail", checkpoint=FetchCheckpoint())

    assert cursor.total == 2
    mailbox_call = json.loads(bodies[0])["methodCalls"][0]
    assert mailbox_call[1]["filter"] == {"name": "imail"}
    email_call = json.loads(bodies[1])["methodCalls"][0]
    assert email_call[1]["filter"] == {"inMailbox": "P3J6T"}


def test_query_label_combines_inMailbox_and_after_with_and():
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        body = request.read()
        bodies.append(body)
        method = json.loads(body)["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        return httpx.Response(200, json={"methodResponses": [["Email/query", {"ids": []}, "q"]]})

    client = make_client(handler)
    client.query_label(label="imail", checkpoint=FetchCheckpoint("2026-08-01T00:00:00Z"))

    email_call = json.loads(bodies[1])["methodCalls"][0]
    assert email_call[1]["filter"] == {
        "operator": "AND",
        "conditions": [
            {"inMailbox": "P3J6T"},
            {"after": "2026-08-01T00:00:00Z"},
        ],
    }


def test_query_label_sends_limit_when_given():
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        body = request.read()
        bodies.append(body)
        method = json.loads(body)["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        return httpx.Response(
            200, json={"methodResponses": [["Email/query", {"ids": ["1"]}, "q"]]}
        )

    client = make_client(handler)
    client.query_label(label="imail", checkpoint=FetchCheckpoint(), limit=5)

    email_call = json.loads(bodies[1])["methodCalls"][0]
    assert email_call[1]["limit"] == 5


def test_query_label_excludes_ids_already_seen_at_the_watermark():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        body = json.loads(request.read())
        method = body["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        # Fastmail's inclusive `after` re-returns the boundary item "1".
        return httpx.Response(
            200, json={"methodResponses": [["Email/query", {"ids": ["1", "2"]}, "q"]]}
        )

    client = make_client(handler)
    checkpoint = FetchCheckpoint("2026-08-01T00:00:00Z", frozenset({"1"}))
    cursor = client.query_label(label="imail", checkpoint=checkpoint)

    assert cursor.total == 1


def test_query_label_cursor_yields_full_records():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        body = json.loads(request.read())
        method = body["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        if method == "Email/query":
            return httpx.Response(
                200, json={"methodResponses": [["Email/query", {"ids": ["1", "2"]}, "q"]]}
            )
        ids = body["methodCalls"][0][1]["ids"]
        return httpx.Response(
            200,
            json={
                "methodResponses": [
                    [
                        "Email/get",
                        {
                            "list": [
                                {
                                    "id": email_id,
                                    "receivedAt": "2026-08-01T00:00:00Z",
                                    "subject": f"subject {email_id}",
                                }
                                for email_id in ids
                            ]
                        },
                        "g",
                    ]
                ]
            },
        )

    client = make_client(handler)
    cursor = client.query_label(label="imail", checkpoint=FetchCheckpoint())

    records = list(cursor)

    assert [r.id for r in records] == ["1", "2"]
    assert records[0].raw["subject"] == "subject 1"
    assert records[1].raw["subject"] == "subject 2"


def test_connect_caps_get_batch_size_at_preferred_when_server_allows_more():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SESSION)  # maxObjectsInGet: 500

    client = make_client(handler)

    assert client._get_batch_size == PREFERRED_GET_BATCH_SIZE


def test_connect_respects_server_max_when_lower_than_preferred():
    small_max_session = {
        **SESSION,
        "capabilities": {"urn:ietf:params:jmap:core": {"maxObjectsInGet": 3}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=small_max_session)

    client = make_client(handler)

    assert client._get_batch_size == 3


def test_query_label_cursor_batches_get_calls_by_maxObjectsInGet():
    small_batch_session = {
        **SESSION,
        "capabilities": {"urn:ietf:params:jmap:core": {"maxObjectsInGet": 2}},
    }
    get_calls: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=small_batch_session)
        body = json.loads(request.read())
        method = body["methodCalls"][0][0]
        if method == "Mailbox/query":
            return mailbox_query_response(["P3J6T"])
        if method == "Email/query":
            return httpx.Response(
                200,
                json={
                    "methodResponses": [
                        ["Email/query", {"ids": ["1", "2", "3", "4", "5"]}, "q"]
                    ]
                },
            )
        ids = body["methodCalls"][0][1]["ids"]
        get_calls.append(ids)
        return httpx.Response(
            200,
            json={
                "methodResponses": [
                    [
                        "Email/get",
                        {"list": [{"id": i, "receivedAt": "2026-08-01T00:00:00Z"} for i in ids]},
                        "g",
                    ]
                ]
            },
        )

    client = make_client(handler)
    cursor = client.query_label(label="imail", checkpoint=FetchCheckpoint())
    records = list(cursor)

    assert [r.id for r in records] == ["1", "2", "3", "4", "5"]
    assert get_calls == [["1", "2"], ["3", "4"], ["5"]]


def test_query_label_raises_if_mailbox_name_is_ambiguous_or_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        return mailbox_query_response([])

    client = make_client(handler)
    with pytest.raises(ValueError):
        client.query_label(label="imail", checkpoint=FetchCheckpoint())


def test_get_email_returns_record():
    captured: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        captured["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "methodResponses": [
                    [
                        "Email/get",
                        {"list": [{"id": "1", "receivedAt": "2026-08-01T00:00:00Z", "subject": "hi"}]},
                        "g",
                    ]
                ]
            },
        )

    client = make_client(handler)
    [record] = client._get_emails(["1"])

    assert record.id == "1"
    assert record.received_at == "2026-08-01T00:00:00Z"
    assert record.raw["subject"] == "hi"
    call = json.loads(captured["body"])["methodCalls"][0]
    assert call[1]["fetchTextBodyValues"] is True
    assert call[1]["fetchHTMLBodyValues"] is True
    assert "textBody" in call[1]["properties"]
    assert "htmlBody" in call[1]["properties"]


def test_get_emails_preserves_requested_order_even_if_response_is_unordered():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        return httpx.Response(
            200,
            json={
                "methodResponses": [
                    [
                        "Email/get",
                        {
                            "list": [
                                {"id": "2", "receivedAt": "2026-08-02T00:00:00Z"},
                                {"id": "1", "receivedAt": "2026-08-01T00:00:00Z"},
                            ]
                        },
                        "g",
                    ]
                ]
            },
        )

    client = make_client(handler)
    records = client._get_emails(["1", "2"])

    assert [r.id for r in records] == ["1", "2"]


def test_get_emails_raises_if_any_id_not_found():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        return httpx.Response(
            200,
            json={
                "methodResponses": [
                    [
                        "Email/get",
                        {
                            "list": [{"id": "1", "receivedAt": "2026-08-01T00:00:00Z"}],
                            "notFound": ["2"],
                        },
                        "g",
                    ]
                ]
            },
        )

    client = make_client(handler)
    with pytest.raises(ValueError):
        client._get_emails(["1", "2"])
