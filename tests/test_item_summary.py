from imail.item_summary import (
    has_item_summary,
    item_summary_path,
    list_item_summary_ids,
    write_item_summary,
)
from imail.paths import item_summary_dir
from imail.summarize import ItemSummary


def make_summary(id_: str) -> ItemSummary:
    return ItemSummary(id=id_, summary="a summary", labels=["a", "b"])


def test_write_creates_one_file_per_id():
    path = write_item_summary(make_summary("1"))

    assert path == item_summary_dir() / "1.json"
    assert path.exists()


def test_rewriting_same_id_is_idempotent():
    write_item_summary(make_summary("1"))
    write_item_summary(make_summary("1"))

    files = list(item_summary_dir().glob("*.json"))
    assert len(files) == 1


def test_has_item_summary_reflects_existence():
    assert not has_item_summary("1")

    write_item_summary(make_summary("1"))

    assert has_item_summary("1")


def test_item_summary_path_matches_write_location():
    write_item_summary(make_summary("1"))

    assert item_summary_path("1").exists()


def test_list_item_summary_ids_returns_all_ids():
    write_item_summary(make_summary("1"))
    write_item_summary(make_summary("2"))

    assert list_item_summary_ids() == {"1", "2"}


def test_list_item_summary_ids_when_directory_does_not_exist_yet():
    assert list_item_summary_ids() == set()
