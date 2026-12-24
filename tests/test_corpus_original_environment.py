import csv
import hashlib
import io
import sqlite3
import zipfile
import pytest
from benchmarks.corpus_original_environment import extract_archive


def fixture_archive(tmp_path, ambiguous=False):
    path = tmp_path / "original.sqlite"
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE publication ("Article Title" TEXT, "Abstract" TEXT, "DOI" TEXT, included INT)')
        db.executemany('INSERT INTO publication VALUES(?,?,?,?)', [
            ("B", "Example two", "10.1234/b", 1),
            ("A", "Example one", "10.1234/a", 0)])
        db.execute("CREATE TABLE unrelated (id INTEGER, label TEXT)")
        if ambiguous:
            db.execute("CREATE TABLE duplicate AS SELECT * FROM publication")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(path, "../../untrusted.sqlite")
    return buf.getvalue()


def test_original_archive_projects_only_bibliographic_fields(tmp_path):
    data = fixture_archive(tmp_path)
    md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
    raw, meta = extract_archive(data, expected_rows=2, expected_md5=md5)
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    assert rows == [
        {"title": "A", "abstract": "Example one", "doi": "10.1234/a"},
        {"title": "B", "abstract": "Example two", "doi": "10.1234/b"}]
    assert meta["table"] == "publication" and meta["rows"] == 2
    with pytest.raises(ValueError, match="checksum"):
        extract_archive(data, expected_rows=2, expected_md5="wrong")


def test_original_archive_rejects_ambiguous_table(tmp_path):
    data = fixture_archive(tmp_path, ambiguous=True)
    with pytest.raises(ValueError, match="exactly one"):
        extract_archive(data, expected_rows=2, expected_md5=hashlib.md5(data, usedforsecurity=False).hexdigest())
