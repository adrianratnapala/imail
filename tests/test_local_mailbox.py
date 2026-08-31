from imail.jmap import EmailRecord
from imail.local_mailbox import write_mail_item
from imail.paths import local_mailbox_dir


def make_item(id_: str) -> EmailRecord:
    return EmailRecord(id=id_, received_at="2026-08-01T00:00:00Z", raw={"id": id_, "subject": "hi"})


def test_write_creates_one_file_per_id():
    path = write_mail_item(make_item("1"))

    assert path == local_mailbox_dir() / "1.json"
    assert path.exists()


def test_rewriting_same_id_is_idempotent():
    write_mail_item(make_item("1"))
    write_mail_item(make_item("1"))

    files = list(local_mailbox_dir().glob("*.json"))
    assert len(files) == 1
