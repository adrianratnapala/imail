import pytest

from imail.checkpoint import FetchCheckpoint, load_checkpoint
from imail.fetch import run
from imail.jmap import EmailRecord
from imail.local_mailbox import local_mailbox_dir


class FakeClient:
    """A fake JMAPClientProtocol over an in-memory list of Mail Items."""

    def __init__(self, items: list[EmailRecord], fail_on: str | None = None):
        self._items = items
        self._fail_on = fail_on

    def query_label(
        self, label: str, checkpoint: FetchCheckpoint, limit: int | None = None
    ) -> list[str]:
        after = checkpoint.jmap_after()
        items = self._items
        if after is not None:
            items = [i for i in items if i.received_at > after]
        ids = [i.id for i in items]
        if limit is not None:
            ids = ids[:limit]
        return ids

    def get_email(self, email_id: str) -> EmailRecord:
        if email_id == self._fail_on:
            raise RuntimeError("simulated transient JMAP error")
        return next(i for i in self._items if i.id == email_id)


def item(id_: str, received_at: str) -> EmailRecord:
    return EmailRecord(id=id_, received_at=received_at, raw={"id": id_, "receivedAt": received_at})


def test_run_fetches_all_candidates_and_advances_checkpoint():
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    result = run(FakeClient(items), label="imail")

    assert result.fetched == 2
    assert (local_mailbox_dir() / "1.json").exists()
    assert (local_mailbox_dir() / "2.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-02T00:00:00Z"


def test_second_run_only_fetches_new_items():
    first_batch = [item("1", "2026-08-01T00:00:00Z")]
    run(FakeClient(first_batch), label="imail")

    second_batch = first_batch + [item("2", "2026-08-02T00:00:00Z")]
    result = run(FakeClient(second_batch), label="imail")

    assert result.fetched == 1
    assert (local_mailbox_dir() / "2.json").exists()


def test_running_twice_over_the_same_items_is_idempotent():
    items = [item("1", "2026-08-01T00:00:00Z")]
    run(FakeClient(items), label="imail")

    result = run(FakeClient(items), label="imail")

    assert result.fetched == 0
    assert len(list(local_mailbox_dir().glob("*.json"))) == 1


def test_failure_partway_through_halts_but_keeps_prior_progress():
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    with pytest.raises(RuntimeError):
        run(FakeClient(items, fail_on="2"), label="imail")

    assert (local_mailbox_dir() / "1.json").exists()
    assert not (local_mailbox_dir() / "2.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-01T00:00:00Z"


def test_limit_caps_how_many_items_are_fetched():
    items = [
        item("1", "2026-08-01T00:00:00Z"),
        item("2", "2026-08-02T00:00:00Z"),
        item("3", "2026-08-03T00:00:00Z"),
    ]

    result = run(FakeClient(items), label="imail", limit=2)

    assert result.fetched == 2
    assert (local_mailbox_dir() / "1.json").exists()
    assert (local_mailbox_dir() / "2.json").exists()
    assert not (local_mailbox_dir() / "3.json").exists()
    checkpoint = load_checkpoint()
    assert checkpoint.last_received_at == "2026-08-02T00:00:00Z"


def test_no_write_skips_local_mailbox_and_checkpoint_but_still_prints(capsys):
    items = [item("1", "2026-08-01T00:00:00Z"), item("2", "2026-08-02T00:00:00Z")]

    result = run(FakeClient(items), label="imail", write=False)

    assert result.fetched == 2
    assert not local_mailbox_dir().exists()
    assert load_checkpoint() == FetchCheckpoint()
    out = capsys.readouterr().out
    assert "[1/2]" in out
    assert "[2/2]" in out
