from imail.checkpoint import FetchCheckpoint, load_checkpoint, save_checkpoint
from imail.paths import fetch_checkpoint_path


def test_missing_checkpoint_starts_empty():
    assert load_checkpoint() == FetchCheckpoint()


def test_advance_updates_watermark():
    checkpoint = FetchCheckpoint().advance(received_at="2026-08-01T00:00:00Z", email_id="42")
    assert checkpoint.last_received_at == "2026-08-01T00:00:00Z"
    assert checkpoint.last_id == "42"


def test_save_then_load_round_trips():
    checkpoint = FetchCheckpoint().advance(received_at="2026-08-01T00:00:00Z", email_id="42")
    save_checkpoint(checkpoint)

    assert load_checkpoint() == checkpoint
    assert fetch_checkpoint_path().exists()
