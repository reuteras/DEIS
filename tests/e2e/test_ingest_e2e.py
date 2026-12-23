"""End-to-end checks of ingest/ingest.py on what the unpack run produced.

Like test_unpack_e2e.py, runs only against a finished tests/e2e/run.sh,
which ingests into a real Elasticsearch (set up by the real setup script) and
leaves every document in documents.json.
"""

import hashlib
import json
import os
from pathlib import Path

import pytest

E2E_DIR = os.environ.get("DEIS_E2E_DIR")

pytestmark = pytest.mark.skipif(not E2E_DIR, reason="needs DEIS_E2E_DIR from tests/e2e/run.sh (Docker)")


@pytest.fixture(scope="module")
def run_dir() -> Path:
    assert E2E_DIR is not None
    return Path(E2E_DIR)


@pytest.fixture(scope="module")
def manifest(run_dir: Path) -> dict[str, str]:
    return json.loads((run_dir / "manifest.json").read_text())


@pytest.fixture(scope="module")
def documents(run_dir: Path) -> dict[str, dict]:
    """Every indexed document, by its _id (the file's sha256)."""
    hits = json.loads((run_dir / "documents.json").read_text())["hits"]
    assert hits["total"]["value"] == len(hits["hits"])
    return {hit["_id"]: hit["_source"] for hit in hits["hits"]}


def _by_name(documents: dict[str, dict], name: str) -> dict:
    matches = [doc for doc in documents.values() if Path(doc["filename"]).name == name]
    assert len(matches) == 1
    return matches[0]


def _content(document: dict) -> str:
    return document.get("attachment", {}).get("content", "")


def test_run_completed(run_dir: Path) -> None:
    assert (run_dir / "status" / "ingest_done").is_file()


def test_every_extracted_file_is_indexed(run_dir: Path, documents: dict[str, dict]) -> None:
    files = [path for path in (run_dir / "extracted" / "files").rglob("*") if path.is_file()]
    assert files
    assert {hashlib.sha256(path.read_bytes()).hexdigest() for path in files} == set(documents)


def test_nested_file_has_its_full_source_chain(documents: dict[str, dict], manifest: dict[str, str]) -> None:
    note = _by_name(documents, "secret-note.txt")
    assert "DEIS-E2E-NESTED-MARKER" in _content(note)

    chain = note["source_chain"]
    assert [Path(name).name for name in chain["filenames"]] == [
        "nested.zip",
        "inner.tar.gz",
        "inner.tar",
        "deepest.zip",
    ]
    assert chain["sha256s"][0] == manifest["nested.zip"]
    assert len(set(chain["sha256s"])) == 4
    assert note["nesting_depth"] == 4


def test_file_from_password_protected_archive_is_searchable(
    documents: dict[str, dict], manifest: dict[str, str]
) -> None:
    note = _by_name(documents, "protected-note.txt")
    assert "DEIS-E2E-PROTECTED-MARKER" in _content(note)
    assert note["source_chain"]["sha256s"] == [manifest["known-password.zip"]]


@pytest.mark.parametrize(
    ("fixture_name", "status"),
    [
        ("zip-slip.zip", "unsafe"),
        ("bomb.zip", "unsafe"),
        ("corrupt.zip", "corrupt"),
        ("unknown-password.zip", "encrypted"),
    ],
)
def test_unextracted_archive_is_indexed_with_the_reason(
    fixture_name: str, status: str, documents: dict[str, dict], manifest: dict[str, str]
) -> None:
    assert documents[manifest[fixture_name]]["extraction_status"] == status


@pytest.mark.parametrize("name", ["scanned.png.ocr.txt", "scanned.pdf.ocr.txt"])
def test_scanned_text_is_searchable(name: str, documents: dict[str, dict]) -> None:
    assert "harbour office" in _content(_by_name(documents, name))


def test_scanned_pdf_itself_is_indexed_without_text(documents: dict[str, dict], manifest: dict[str, str]) -> None:
    pdf = documents[manifest["scanned.pdf"]]
    assert pdf["attachment"]["content_type"] == "application/pdf"
    assert _content(pdf).strip() == ""


def test_pdf_with_text_keeps_its_own_text(documents: dict[str, dict], manifest: dict[str, str]) -> None:
    assert "real text" in _content(documents[manifest["captioned.pdf"]])
