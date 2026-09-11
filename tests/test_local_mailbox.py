from imail.jmap import EmailRecord
from imail.local_mailbox import list_mail_item_ids, read_mail_item, write_mail_item
from imail.paths import local_mailbox_dir


def make_item(id_: str) -> EmailRecord:
    return EmailRecord(
        id=id_,
        received_at="2026-08-01T00:00:00Z",
        raw={"id": id_, "receivedAt": "2026-08-01T00:00:00Z", "subject": "hi"},
    )


def test_write_creates_one_file_per_id():
    path = write_mail_item(make_item("1"))

    assert path == local_mailbox_dir() / "1.json"
    assert path.exists()


def test_rewriting_same_id_is_idempotent():
    write_mail_item(make_item("1"))
    write_mail_item(make_item("1"))

    files = list(local_mailbox_dir().glob("*.json"))
    assert len(files) == 1


def test_list_mail_item_ids_returns_all_ids():
    write_mail_item(make_item("1"))
    write_mail_item(make_item("2"))

    assert list_mail_item_ids() == {"1", "2"}


def test_read_mail_item_returns_what_was_written():
    write_mail_item(make_item("1"))

    record = read_mail_item("1")

    assert record.id == "1"
    assert record.received_at == "2026-08-01T00:00:00Z"
    assert record.raw["subject"] == "hi"
