import json

import httpx
import pytest

from imail.checkpoint import FetchCheckpoint, load_checkpoint
from imail.fetch import run
from imail.jmap import EmailRecord, JMAPClient
from imail.local_mailbox import local_mailbox_dir

def item(id_: str, received_at: str) -> EmailRecord:
    return EmailRecord(id=id_, received_at=received_at, raw={"id": id_, "receivedAt": received_at})


def make_real_client(
    items: list[EmailRecord],
    fail_on: str | None = None,
    mailbox_id: str = "P3J6T",
    max_objects_in_get: int = 500,
) -> JMAPClient:
    """A real JMAPClient backed by a fake in-memory JMAP "server" over `items`.

    Simulates just enough of Fastmail's JMAP surface for fetch.run() tests:
    session discovery, resolving a Mailbox by name, Email/query filtered by
    after/limit, and Email/get for whatever ids are asked for -- regardless
    of how many land in one call, so this doesn't need to change when
    JMAPClient's batch size changes. max_objects_in_get lets a test force a
    specific batch size where the batch boundary itself is what's being
    tested; the default (500) means the whole item list normally lands in
    one Email/get call, same as production against a real Fastmail-sized
    maxObjectsInGet.
    """
    session = {
        "apiUrl": "https://jmap.example.test/api",
        "primaryAccounts": {"urn:ietf:params:jmap:mail": "u1"},
        "capabilities": {"urn:ietf:params:jmap:core": {"maxObjectsInGet": max_objects_in_get}},
    }
    by_id = {i.id: i for i in items}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/session":
            return httpx.Response(200, json=session)
        body = json.loads(request.read())
        method, args, call_id = body["methodCalls"][0]
        if method == "Mailbox/query":
            return httpx.Response(
                200,
                json={"methodResponses": [["Mailbox/query", {"ids": [mailbox_id]}, call_id]]},
            )
        if method == "Email/query":
            filter_ = args["filter"]
            conditions = filter_.get("conditions", [filter_])
            after = next((c["after"] for c in conditions if "after" in c), None)
            candidates = items
            if after is not None:
                # Real Fastmail's `after` is inclusive (>=), confirmed
                # against the live server -- not the >  a naive reading
                # of "received after this date" would suggest.
                candidates = [i for i in candidates if i.received_at >= after]
            ids = [i.id for i in candidates]
            if "limit" in args:
                ids = ids[: args["limit"]]
            return httpx.Response(
                200, json={"methodResponses": [["Email/query", {"ids": ids}, call_id]]}
            )
        # Email/get
        requested = args["ids"]
        if fail_on in requested:
            return httpx.Response(500, json={"type": "serverFail"})
        records = [by_id[i].raw for i in requested]
        return httpx.Response(
            200, json={"methodResponses": [["Email/get", {"list": records}, call_id]]}
        )

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return JMAPClient.connect(session_url="https://jmap.example.test/session", token="t", http=http)


def test_run_fetches_all_candidates_and_advances_checkpoint():
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    result = run(make_real_client(items), label="imail")

    assert result.fetched == 2
    assert (local_mailbox_dir() / "1.json").exists()
    assert (local_mailbox_dir() / "2.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-02T00:00:00Z"


def test_second_run_only_fetches_new_items():
    first_batch = [item("1", "2026-08-01T00:00:00Z")]
    run(make_real_client(first_batch), label="imail")

    second_batch = first_batch + [item("2", "2026-08-02T00:00:00Z")]
    result = run(make_real_client(second_batch), label="imail")

    assert result.fetched == 1
    assert (local_mailbox_dir() / "2.json").exists()


def test_running_twice_over_the_same_items_is_idempotent():
    items = [item("1", "2026-08-01T00:00:00Z")]
    run(make_real_client(items), label="imail")

    result = run(make_real_client(items), label="imail")

    assert result.fetched == 0
    assert len(list(local_mailbox_dir().glob("*.json"))) == 1


def test_failure_partway_through_halts_but_keeps_prior_progress():
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    # max_objects_in_get=1 forces one item per Email/get call, so item 1's
    # batch completes and is persisted before item 2's separate batch fails.
    with pytest.raises(httpx.HTTPStatusError):
        run(make_real_client(items, fail_on="2", max_objects_in_get=1), label="imail")

    assert (local_mailbox_dir() / "1.json").exists()
    assert not (local_mailbox_dir() / "2.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-01T00:00:00Z"


def test_failure_within_a_batch_loses_the_whole_batch():
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    # Default batch size comfortably covers both items in one Email/get
    # call, so item 2 failing takes item 1 down with it -- neither was
    # written, since neither was yielded before the call itself failed.
    with pytest.raises(httpx.HTTPStatusError):
        run(make_real_client(items, fail_on="2"), label="imail")

    assert not (local_mailbox_dir() / "1.json").exists()
    assert not (local_mailbox_dir() / "2.json").exists()
    assert load_checkpoint() == FetchCheckpoint()


def test_limit_caps_how_many_items_are_fetched():
    items = [
        item("1", "2026-08-01T00:00:00Z"),
        item("2", "2026-08-02T00:00:00Z"),
        item("3", "2026-08-03T00:00:00Z"),
    ]

    result = run(make_real_client(items), label="imail", limit=2)

    assert result.fetched == 2
    assert (local_mailbox_dir() / "1.json").exists()
    assert (local_mailbox_dir() / "2.json").exists()
    assert not (local_mailbox_dir() / "3.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-02T00:00:00Z"


def test_no_write_skips_local_mailbox_and_checkpoint_but_still_prints(capsys):
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    result = run(make_real_client(items), label="imail", write=False)

    assert result.fetched == 2
    assert not local_mailbox_dir().exists()
    assert load_checkpoint() == FetchCheckpoint()
    out = capsys.readouterr().out
    assert "[1/2]" in out
    assert "[2/2]" in out
