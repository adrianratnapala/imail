import pytest

from imail.jmap import EmailRecord
from imail.summarize import DummySummarizer, ItemSummary


def item(id_: str) -> EmailRecord:
    return EmailRecord(id=id_, received_at="2026-08-01T00:00:00Z", raw={"subject": "hi"})


def test_dummy_summarizer_returns_one_summary_per_item():
    items = [item("1"), item("2")]

    results = DummySummarizer().summarize(items)

    assert [r.id for r in results] == ["1", "2"]
    assert all(isinstance(r, ItemSummary) for r in results)
    assert all(r.labels for r in results)


def test_dummy_summarizer_raises_on_fail_on_id():
    items = [item("1"), item("2")]

    with pytest.raises(RuntimeError):
        DummySummarizer(fail_on="2").summarize(items)


def test_dummy_summarizer_omits_drop_id():
    items = [item("1"), item("2")]

    results = DummySummarizer(drop_id="2").summarize(items)

    assert [r.id for r in results] == ["1"]
