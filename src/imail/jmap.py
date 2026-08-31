"""A minimal JMAP (RFC 8620 / RFC 8621) client -- just enough for FETCHING.

Only the JMAP surface FETCHING actually needs is implemented: session
discovery, Email/query filtered by a Label and a receivedAt watermark, and
Email/get for full headers+body. This is not a general-purpose JMAP
library, and it has never been run against a real JMAP server -- see the
tests in tests/test_jmap.py (which exercise it against a mocked HTTP
transport) and the local-testing-options discussion for how to close that
gap before this touches real Fastmail.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import httpx

MAIL_CAPABILITY = "urn:ietf:params:jmap:mail"
CORE_CAPABILITY = "urn:ietf:params:jmap:core"

EMAIL_PROPERTIES = [
    "id",
    "receivedAt",
    "from",
    "to",
    "cc",
    "subject",
    "keywords",
    "headers",
    "textBody",
    "htmlBody",
    "bodyValues",
]


@dataclass(frozen=True)
class EmailRecord:
    """One Mail Item, as FETCHING hands it to the Local Mailbox."""

    id: str
    received_at: str
    raw: dict[str, Any]


class JMAPClientProtocol(Protocol):
    """What fetch.run() needs from a JMAP client -- lets tests substitute a fake."""

    def query_whitelisted_ids(self, label: str, after: str | None) -> list[str]: ...

    def get_email(self, email_id: str) -> EmailRecord: ...


class JMAPClient:
    """Talks to a real JMAP server over HTTP.

    `http` is injectable so tests (and, later, a local mock/self-hosted
    JMAP server) can swap out the transport without touching real Fastmail.
    """

    def __init__(self, session_url: str, token: str, http: httpx.Client | None = None):
        self._session_url = session_url
        self._http = http or httpx.Client(
            headers={"Authorization": f"Bearer {token}"}, timeout=30.0
        )
        self._api_url: str | None = None
        self._account_id: str | None = None

    def discover(self) -> None:
        """Fetches the JMAP Session object to learn the API URL and account id."""
        resp = self._http.get(self._session_url)
        resp.raise_for_status()
        session = resp.json()
        self._api_url = session["apiUrl"]
        self._account_id = session["primaryAccounts"][MAIL_CAPABILITY]

    def _call(self, method_calls: list[list[Any]]) -> list[Any]:
        if self._api_url is None:
            raise RuntimeError("discover() must be called before making JMAP requests")
        request = {
            "using": [CORE_CAPABILITY, MAIL_CAPABILITY],
            "methodCalls": method_calls,
        }
        resp = self._http.post(self._api_url, json=request)
        resp.raise_for_status()
        return resp.json()["methodResponses"]

    def query_whitelisted_ids(self, label: str, after: str | None) -> list[str]:
        """Mail Item ids carrying `label`, received after the watermark, oldest first.

        Known simplification: this uses a strict receivedAt watermark, so
        two Mail Items with the exact same receivedAt timestamp at the
        checkpoint boundary could in principle be mishandled. A protocol-
        correct fix is JMAP's own Email/queryChanges + queryState
        mechanism; left for later, see docs/requirements.md Open Questions.
        """
        conditions: list[dict[str, Any]] = [{"hasKeyword": label}]
        if after is not None:
            conditions.append({"after": after})
        filter_ = (
            conditions[0]
            if len(conditions) == 1
            else {"operator": "AND", "conditions": conditions}
        )
        call = [
            "Email/query",
            {
                "accountId": self._account_id,
                "filter": filter_,
                "sort": [{"property": "receivedAt", "isAscending": True}],
            },
            "q",
        ]
        [_, response, _] = self._call([call])[0]
        return response["ids"]

    def get_email(self, email_id: str) -> EmailRecord:
        call = [
            "Email/get",
            {
                "accountId": self._account_id,
                "ids": [email_id],
                "properties": EMAIL_PROPERTIES,
                "fetchTextBodyValues": True,
                "fetchHTMLBodyValues": True,
            },
            "g",
        ]
        [_, response, _] = self._call([call])[0]
        [raw] = response["list"]
        return EmailRecord(id=raw["id"], received_at=raw["receivedAt"], raw=raw)
