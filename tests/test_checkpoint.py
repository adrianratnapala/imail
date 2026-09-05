import pytest

from imail.checkpoint import FetchCheckpoint, advance, load_checkpoint, save_checkpoint
from imail.jmap import EmailRecord
from imail.paths import fetch_checkpoint_path


def item(received_at: str, id_: str = "x") -> EmailRecord:
    return EmailRecord(id=id_, received_at=received_at, raw={})


def test_missing_checkpoint_is_infinite_past():
    checkpoint = load_checkpoint()
    assert checkpoint == FetchCheckpoint()
    assert checkpoint.jmap_after() is None


def test_advance_updates_watermark():
    checkpoint = advance(FetchCheckpoint(), item("2026-08-01T00:00:00Z", "1"))
    assert checkpoint.last_received_at == "2026-08-01T00:00:00Z"
    assert checkpoint.seen_ids_at_last_received_at == frozenset({"1"})


def test_advance_raises_if_it_would_go_backwards():
    checkpoint = advance(FetchCheckpoint(), item("2026-08-02T00:00:00Z"))
    with pytest.raises(ValueError):
        advance(checkpoint, item("2026-08-01T00:00:00Z"))


def test_advance_accumulates_seen_ids_at_the_same_timestamp():
    checkpoint = advance(FetchCheckpoint(), item("2026-08-01T00:00:00Z", "1"))
    checkpoint = advance(checkpoint, item("2026-08-01T00:00:00Z", "2"))

    assert checkpoint.last_received_at == "2026-08-01T00:00:00Z"
    assert checkpoint.seen_ids_at_last_received_at == frozenset({"1", "2"})


def test_advance_resets_seen_ids_once_the_timestamp_moves_forward():
    checkpoint = advance(FetchCheckpoint(), item("2026-08-01T00:00:00Z", "1"))
    checkpoint = advance(checkpoint, item("2026-08-02T00:00:00Z", "2"))

    assert checkpoint.seen_ids_at_last_received_at == frozenset({"2"})


def test_save_then_load_round_trips():
    checkpoint = advance(FetchCheckpoint(), item("2026-08-01T00:00:00Z", "1"))
    checkpoint = advance(checkpoint, item("2026-08-01T00:00:00Z", "2"))
    save_checkpoint(checkpoint)

    assert load_checkpoint() == checkpoint
    assert fetch_checkpoint_path().exists()
