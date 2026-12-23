from pomodoro.paths import dir_writable


def test_dir_writable_preserves_existing_write_test_file(tmp_path):
    existing = tmp_path / ".write_test"
    existing.write_text("keep this file", encoding="utf-8")

    assert dir_writable(str(tmp_path))
    assert existing.read_text(encoding="utf-8") == "keep this file"


def test_dir_writable_removes_its_temporary_probe(tmp_path):
    assert dir_writable(str(tmp_path))
    assert list(tmp_path.iterdir()) == []
