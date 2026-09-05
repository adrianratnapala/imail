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

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import httpx

if TYPE_CHECKING:
    from imail.checkpoint import FetchCheckpoint

logger = logging.getLogger("imail.jmap")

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

    def query_label(
        self, label: str, checkpoint: FetchCheckpoint, limit: int | None = None
    ) -> list[str]: ...

    def get_email(self, email_id: str) -> EmailRecord: ...


class JMAPClient:
    """Talks to a real JMAP server over HTTP.

    Construct via `JMAPClient.connect()`, not `JMAPClient(...)` directly --
    that's what guarantees `_api_url`/`_account_id` are always real values
    on any instance you hold, rather than Optional fields every caller has
    to check. `http` is injectable so tests (and, later, a local
    mock/self-hosted JMAP server) can swap out the transport without
    touching real Fastmail.
    """

    def __init__(self, session_url: str, api_url: str, account_id: str, http: httpx.Client):
        self._session_url = session_url
        self._api_url = api_url
        self._account_id = account_id
        self._http = http

    @classmethod
    def connect(
        cls, session_url: str, token: str, http: httpx.Client | None = None
    ) -> "JMAPClient":
        """Discovers the JMAP Session and returns a ready-to-use client."""
        http = http or httpx.Client(
            headers={"Authorization": f"Bearer {token}"}, timeout=30.0
        )
        resp = http.get(session_url)
        resp.raise_for_status()
        session = resp.json()
        return cls(
            session_url=session_url,
            api_url=session["apiUrl"],
            account_id=session["primaryAccounts"][MAIL_CAPABILITY],
            http=http,
        )

    def _call(self, method_calls: list[list[Any]]) -> list[Any]:
        request = {
            "using": [CORE_CAPABILITY, MAIL_CAPABILITY],
            "methodCalls": method_calls,
        }
        logger.debug("JMAP request: %s", request)
        resp = self._http.post(self._api_url, json=request)
        resp.raise_for_status()
        response = resp.json()
        logger.debug("JMAP response: %s", response)
        return response["methodResponses"]

    def _resolve_mailbox_id(self, name: str) -> str:
        """The JMAP Mailbox id for a Fastmail folder/Label by its display name.

        Fastmail's Labels UI mode displays Mailbox membership as label
        chips, but under JMAP a Label is still backed by a real Mailbox --
        `hasKeyword` never finds it, `inMailbox` does, but that needs the
        Mailbox's id, not its human-readable name. This resolves that name
        to an id via Mailbox/query, whose `name` filter is an exact match
        per RFC 8621.
        """
        call = [
            "Mailbox/query",
            {"accountId": self._account_id, "filter": {"name": name}},
            "m",
        ]
        [_, response, _] = self._call([call])[0]
        ids = response["ids"]
        if len(ids) != 1:
            raise ValueError(f"Expected exactly one Mailbox named {name!r}, found {len(ids)}")
        return ids[0]

    def query_label(
        self, label: str, checkpoint: FetchCheckpoint, limit: int | None = None
    ) -> list[str]:
        """Mail Item ids carrying `label`, received after the checkpoint, oldest first.

        limit caps how many ids the server returns, via JMAP's own `limit`
        -- omit for no cap.

        Known simplification: this uses a strict receivedAt watermark, so
        two Mail Items with the exact same receivedAt timestamp at the
        checkpoint boundary could in principle be mishandled. A protocol-
        correct fix is JMAP's own Email/queryChanges + queryState
        mechanism; left for later, see docs/requirements.md Open Questions.

        This method trusts the server's declared `sort` to actually be
        honored -- it doesn't re-sort or verify the returned ids itself.
        That trust isn't unchecked, though: checkpoint.advance() raises if
        a fetched item's receivedAt would move the watermark backwards,
        catching a violation as it happens instead of silently corrupting
        resume state.
        """
        mailbox_id = self._resolve_mailbox_id(label)
        after = checkpoint.jmap_after()
        conditions: list[dict[str, Any]] = [{"inMailbox": mailbox_id}]
        if after is not None:
            conditions.append({"after": after})
        filter_ = (
            conditions[0]
            if len(conditions) == 1
            else {"operator": "AND", "conditions": conditions}
        )
        params: dict[str, Any] = {
            "accountId": self._account_id,
            "filter": filter_,
            "sort": [{"property": "receivedAt", "isAscending": True}],
        }
        if limit is not None:
            params["limit"] = limit
        call = ["Email/query", params, "q"]
        [_, response, _] = self._call([call])[0]
        return response["ids"]

    def get_email(self, email_id: str) -> EmailRecord:
        call = [
            "Email/get",
            {
                "accountId": self._account_id,
                # AR: So it looks liek we can fethc mmulitple IDs in one
                # AR: HTTP request.  We should do that. There is still
                # AR: some sense in keeping the batches capped.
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
