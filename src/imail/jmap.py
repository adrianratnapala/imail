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
from typing import TYPE_CHECKING, Any, Iterator, Protocol

import httpx

if TYPE_CHECKING:
    from imail.checkpoint import FetchCheckpoint

logger = logging.getLogger("imail.jmap")

MAIL_CAPABILITY = "urn:ietf:params:jmap:mail"
CORE_CAPABILITY = "urn:ietf:params:jmap:core"

PREFERRED_GET_BATCH_SIZE = 50
"""Our own target Email/get batch size -- the server's maxObjectsInGet is
a maximum, not a target; a server permitting a much larger batch doesn't
mean we should ask for one. Keeps each batch's response small and bounds
how much a crash mid-batch can force re-fetching."""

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


class EmailCursor(Protocol):
    """A one-pass, known-length stream of Mail Items from a query.

    Iterating fetches each Mail Item's full content -- for now that's one
    Email/get per item under the hood, same as calling get_email in a
    loop would have been. Batching multiple ids into fewer Email/get
    calls is a deferred follow-up and doesn't change this interface when
    it lands -- callers only ever see individual EmailRecords.
    """

    @property
    def total(self) -> int: ...

    def __iter__(self) -> Iterator[EmailRecord]: ...


class JMAPClientProtocol(Protocol):
    """What fetch.run() needs from a JMAP client -- lets tests substitute a fake."""

    def query_label(
        self, label: str, checkpoint: FetchCheckpoint, limit: int | None = None
    ) -> EmailCursor: ...


class _EmailCursor:
    """EmailCursor over ids already returned by an Email/query call."""

    def __init__(self, client: "JMAPClient", ids: list[str]):
        self._client = client
        self._ids = ids

    @property
    def total(self) -> int:
        return len(self._ids)

    def __iter__(self) -> Iterator[EmailRecord]:
        batch_size = self._client._get_batch_size
        for start in range(0, len(self._ids), batch_size):
            batch = self._ids[start : start + batch_size]
            yield from self._client._get_emails(batch)


class JMAPClient:
    """Talks to a real JMAP server over HTTP.

    Construct via `JMAPClient.connect()`, not `JMAPClient(...)` directly --
    that's what guarantees `_api_url`/`_account_id` are always real values
    on any instance you hold, rather than Optional fields every caller has
    to check. `http` is injectable so tests (and, later, a local
    mock/self-hosted JMAP server) can swap out the transport without
    touching real Fastmail.
    """

    def __init__(
        self,
        session_url: str,
        api_url: str,
        account_id: str,
        http: httpx.Client,
        get_batch_size: int,
    ):
        self._session_url = session_url
        self._api_url = api_url
        self._account_id = account_id
        self._http = http
        self._get_batch_size = get_batch_size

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
        max_objects_in_get = session["capabilities"][CORE_CAPABILITY]["maxObjectsInGet"]
        return cls(
            session_url=session_url,
            api_url=session["apiUrl"],
            account_id=session["primaryAccounts"][MAIL_CAPABILITY],
            http=http,
            get_batch_size=min(PREFERRED_GET_BATCH_SIZE, max_objects_in_get),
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
    ) -> EmailCursor:
        """Mail Items carrying `label`, received after the checkpoint, oldest first.

        limit caps how many ids the server returns, via JMAP's own `limit`
        -- omit for no cap. Since ids already seen at the watermark get
        filtered out afterwards (see below), a run can end up processing
        fewer than `limit` genuinely-new items even when more exist -- an
        acceptable imprecision for what `limit` is for (bounding a single
        run, not guaranteeing its exact size).

        Fastmail's `after` filter is inclusive (receivedAt >= after,
        confirmed against the real server), so without filtering, the
        Mail Item that set the current watermark would match -- and get
        re-fetched -- every single run, forever. checkpoint tracks which
        ids were already seen at its own last_received_at specifically to
        exclude those from the ids returned here; this also correctly
        handles several Mail Items sharing one identical timestamp, not
        just the single-item case.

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
        ids = [i for i in response["ids"] if i not in checkpoint.seen_ids_at_last_received_at]
        return _EmailCursor(self, ids)

    def _get_emails(self, ids: list[str]) -> list[EmailRecord]:
        """Full records for `ids`, in the same order as requested.

        Email/get's response order isn't guaranteed to match the request
        -- but query_label's caller (the Fetch Checkpoint machinery) relies
        on receiving Mail Items in the ascending order Email/query sorted
        them in, so this re-orders the response rather than trusting it
        as-is. Raises if any requested id comes back in `notFound` rather
        than silently returning fewer records than asked for.
        """
        call = [
            "Email/get",
            {
                "accountId": self._account_id,
                "ids": ids,
                "properties": EMAIL_PROPERTIES,
                "fetchTextBodyValues": True,
                "fetchHTMLBodyValues": True,
            },
            "g",
        ]
        [_, response, _] = self._call([call])[0]
        if response.get("notFound"):
            raise ValueError(f"Email/get could not find ids: {response['notFound']}")
        by_id = {
            raw["id"]: EmailRecord(id=raw["id"], received_at=raw["receivedAt"], raw=raw)
            for raw in response["list"]
        }
        return [by_id[i] for i in ids]
