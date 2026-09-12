from imail.atomic import write_text_atomic


def test_write_text_atomic_creates_parent_dirs_and_writes_content(tmp_path):
    path = tmp_path / "nested" / "dir" / "file.json"

    write_text_atomic(path, "hello")

    assert path.read_text() == "hello"


def test_write_text_atomic_leaves_no_tmp_file_behind(tmp_path):
    path = tmp_path / "file.json"

    write_text_atomic(path, "hello")

    assert list(tmp_path.glob("*.tmp")) == []


def test_rewriting_same_path_is_idempotent(tmp_path):
    path = tmp_path / "file.json"

    write_text_atomic(path, "one")
    write_text_atomic(path, "two")

    assert path.read_text() == "two"
    assert len(list(tmp_path.glob("*"))) == 1
