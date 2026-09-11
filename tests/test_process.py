import pytest

from imail.item_summary import has_item_summary
from imail.jmap import EmailRecord
from imail.local_mailbox import write_mail_item
from imail.process import run
from imail.summarize import DummySummarizer


def item(id_: str, received_at: str) -> EmailRecord:
    return EmailRecord(id=id_, received_at=received_at, raw={"id": id_, "receivedAt": received_at})


def test_run_is_a_noop_below_min_batch_size():
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))
    write_mail_item(item("2", "2026-08-02T00:00:00Z"))

    result = run(DummySummarizer(), min_batch_size=5)

    assert result.processed == 0
    assert not has_item_summary("1")
    assert not has_item_summary("2")


def test_run_processes_batch_at_or_above_min_batch_size():
    for i in range(1, 6):
        write_mail_item(item(str(i), f"2026-08-0{i}T00:00:00Z"))

    result = run(DummySummarizer(), min_batch_size=5)

    assert result.processed == 5
    for i in range(1, 6):
        assert has_item_summary(str(i))


def test_run_caps_at_max_batch_size_oldest_first():
    for i in range(1, 8):
        write_mail_item(item(str(i), f"2026-08-0{i}T00:00:00Z"))

    result = run(DummySummarizer(), min_batch_size=1, max_batch_size=5)

    assert result.processed == 5
    for i in range(1, 6):
        assert has_item_summary(str(i))
    for i in range(6, 8):
        assert not has_item_summary(str(i))


def test_second_run_picks_up_the_overflow():
    for i in range(1, 8):
        write_mail_item(item(str(i), f"2026-08-0{i}T00:00:00Z"))
    run(DummySummarizer(), min_batch_size=1, max_batch_size=5)

    result = run(DummySummarizer(), min_batch_size=1, max_batch_size=5)

    assert result.processed == 2
    for i in range(6, 8):
        assert has_item_summary(str(i))


def test_limit_bypasses_min_batch_size():
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))

    result = run(DummySummarizer(), min_batch_size=5, limit=1)

    assert result.processed == 1
    assert has_item_summary("1")


def test_no_write_skips_persistence_but_still_prints(capsys):
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))

    result = run(DummySummarizer(), min_batch_size=1, write=False)

    assert result.processed == 1
    assert not has_item_summary("1")
    out = capsys.readouterr().out
    assert "[1/1]" in out


def test_running_twice_over_the_same_items_is_idempotent():
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))
    run(DummySummarizer(), min_batch_size=1)

    result = run(DummySummarizer(), min_batch_size=1)

    assert result.processed == 0


def test_failure_leaves_no_partial_batch_written():
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))
    write_mail_item(item("2", "2026-08-02T00:00:00Z"))

    with pytest.raises(RuntimeError):
        run(DummySummarizer(fail_on="2"), min_batch_size=1)

    assert not has_item_summary("1")
    assert not has_item_summary("2")


def test_mismatched_result_ids_raise_and_write_nothing():
    write_mail_item(item("1", "2026-08-01T00:00:00Z"))
    write_mail_item(item("2", "2026-08-02T00:00:00Z"))

    with pytest.raises(ValueError):
        run(DummySummarizer(drop_id="2"), min_batch_size=1)

    assert not has_item_summary("1")
    assert not has_item_summary("2")
