import json

import httpx

from imail.checkpoint import FetchCheckpoint
from imail.jmap import JMAPClient

SESSION = {
    "apiUrl": "https://jmap.example.test/api",
    "primaryAccounts": {"urn:ietf:params:jmap:mail": "u1"},
}


def make_client(handler) -> JMAPClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return JMAPClient(session_url="https://jmap.example.test/session", token="t", http=http)


def test_discover_reads_api_url_and_account_id():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SESSION)

    client = make_client(handler)
    client.discover()

    assert client._api_url == SESSION["apiUrl"]
    assert client._account_id == "u1"


def test_query_whitelisted_ids_sends_hasKeyword_filter_and_returns_ids():
    captured: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        captured["body"] = request.read()
        return httpx.Response(
            200, json={"methodResponses": [["Email/query", {"ids": ["1", "2"]}, "q"]]}
        )

    client = make_client(handler)
    client.discover()
    ids = client.query_label(label="imail", checkpoint=FetchCheckpoint())

    assert ids == ["1", "2"]
    call = json.loads(captured["body"])["methodCalls"][0]
    assert call[1]["filter"] == {"hasKeyword": "imail"}


def test_query_whitelisted_ids_combines_label_and_after_with_and():
    captured: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=SESSION)
        captured["body"] = request.read()
        return httpx.Response(200, json={"methodResponses": [["Email/query", {"ids": []}, "q"]]})

    client = make_client(handler)
    client.discover()
    client.query_label(label="imail", checkpoint=FetchCheckpoint("2026-08-01T00:00:00Z"))

    call = json.loads(captured["body"])["methodCalls"][0]
    assert call[1]["filter"] == {
        "operator": "AND",
        "conditions": [
            {"hasKeyword": "imail"},
            {"after": "2026-08-01T00:00:00Z"},
        ],
    }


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
    client.discover()
    record = client.get_email("1")

    assert record.id == "1"
    assert record.received_at == "2026-08-01T00:00:00Z"
    assert record.raw["subject"] == "hi"
    call = json.loads(captured["body"])["methodCalls"][0]
    assert call[1]["fetchTextBodyValues"] is True
    assert call[1]["fetchHTMLBodyValues"] is True
    assert "textBody" in call[1]["properties"]
    assert "htmlBody" in call[1]["properties"]
