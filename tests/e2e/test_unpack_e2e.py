"""End-to-end checks of unpack/start.sh against hostile archives.

Runs only when DEIS_E2E_DIR points at a finished run of tests/e2e/run.sh
(the real unpack container, against fixtures from make_fixtures.py); skipped
otherwise, so a plain `pytest` needs no Docker.

The point is "silent data loss is the worst failure mode": every fixture
must end up either extracted or listed in exactly the status file that
explains why it wasn't - never neither, never both.
"""

import json
import os
from pathlib import Path

import pytest

E2E_DIR = os.environ.get("DEIS_E2E_DIR")

pytestmark = pytest.mark.skipif(not E2E_DIR, reason="needs DEIS_E2E_DIR from tests/e2e/run.sh (Docker)")

NESTED_MARKER = "DEIS-E2E-NESTED-MARKER"
PROTECTED_MARKER = "DEIS-E2E-PROTECTED-MARKER"

# Which status file each fixture that is NOT extracted must be listed in.
EXPECTED_STATUS = {
    "zip-slip.zip": "still_unsafe.txt",
    "bomb.zip": "still_unsafe.txt",
    "corrupt.zip": "still_corrupt.txt",
    "unknown-password.zip": "still_encrypted.txt",
}
EXTRACTED = ("nested.zip", "known-password.zip")
STATUS_FILES = ("still_unsafe.txt", "still_corrupt.txt", "still_encrypted.txt", "still_multivolume.txt")


@pytest.fixture(scope="module")
def run_dir() -> Path:
    assert E2E_DIR is not None
    return Path(E2E_DIR)


@pytest.fixture(scope="module")
def manifest(run_dir: Path) -> dict[str, str]:
    return json.loads((run_dir / "manifest.json").read_text())


@pytest.fixture(scope="module")
def status(run_dir: Path) -> dict[str, set[str]]:
    result = {}
    for name in STATUS_FILES:
        path = run_dir / "status" / name
        result[name] = set(path.read_text().split()) if path.is_file() else set()
    return result


@pytest.fixture(scope="module")
def log(run_dir: Path) -> str:
    return (run_dir / "logs" / "unpack.log").read_text()


def _find(run_dir: Path, filename: str) -> list[Path]:
    return [path for path in run_dir.rglob(filename) if path.is_file()]


def test_run_completed(run_dir: Path) -> None:
    assert (run_dir / "status" / "extract_done").is_file()


@pytest.mark.parametrize("fixture_name", sorted(EXPECTED_STATUS))
def test_rejected_fixture_is_listed_in_exactly_its_status_file(
    fixture_name: str, manifest: dict[str, str], status: dict[str, set[str]]
) -> None:
    sha = manifest[fixture_name]
    listed_in = {name for name, shas in status.items() if sha in shas}
    assert listed_in == {EXPECTED_STATUS[fixture_name]}


@pytest.mark.parametrize("fixture_name", EXTRACTED)
def test_extracted_fixture_is_in_no_status_file(
    fixture_name: str, manifest: dict[str, str], status: dict[str, set[str]]
) -> None:
    sha = manifest[fixture_name]
    assert not [name for name, shas in status.items() if sha in shas]


@pytest.mark.parametrize("fixture_name", EXTRACTED)
def test_extracted_original_is_archived(fixture_name: str, run_dir: Path) -> None:
    assert (run_dir / "extracted" / "archive" / fixture_name).is_file()


def test_nested_archive_is_extracted_all_the_way_down(run_dir: Path, manifest: dict[str, str]) -> None:
    notes = _find(run_dir / "extracted" / "files", "secret-note.txt")
    assert len(notes) == 1
    assert notes[0].read_text().strip() == NESTED_MARKER

    # Each archive is unpacked into extracted/files/<its own sha256>/, and
    # lineage.jsonl links every layer to the one it came out of. Walking up
    # from the note must reach nested.zip through all four layers:
    # deepest.zip <- inner.tar <- inner.tar.gz <- nested.zip.
    edges = [json.loads(line) for line in (run_dir / "status" / "lineage.jsonl").read_text().splitlines()]
    parent_of = {edge["sha"]: edge["parent_sha"] for edge in edges}
    chain = [notes[0].parent.name]
    while parent_of.get(chain[-1]):
        chain.append(parent_of[chain[-1]])
    assert len(chain) == 4
    assert chain[-1] == manifest["nested.zip"]
    assert parent_of[manifest["nested.zip"]] == ""


def test_known_password_is_used(run_dir: Path) -> None:
    notes = _find(run_dir / "extracted" / "files", "protected-note.txt")
    assert [note.read_text().strip() for note in notes] == [PROTECTED_MARKER]


def test_zip_slip_writes_nothing_outside_its_destination(run_dir: Path, log: str) -> None:
    assert _find(run_dir, "escaped-by-zip-slip.txt") == []
    assert "escapes the destination directory" in log


def test_bomb_is_not_expanded(run_dir: Path, log: str) -> None:
    assert _find(run_dir, "zeros.bin") == []
    assert "compression ratio" in log


def test_unknown_password_content_stays_unreadable(run_dir: Path) -> None:
    for note in _find(run_dir / "extracted" / "files", "protected-note.txt"):
        assert "never readable" not in note.read_text()


def test_nothing_hit_the_depth_limit(log: str) -> None:
    assert "[DEPTH-LIMIT]" not in log


def test_image_with_text_gets_an_ocr_sidecar(run_dir: Path) -> None:
    sidecars = _find(run_dir / "extracted" / "files", "scanned.png.ocr.txt")
    assert len(sidecars) == 1
    text = sidecars[0].read_text()
    assert "Scanned invoice" in text
    assert "harbour office" in text


def test_scanned_pdf_gets_an_ocr_sidecar_with_every_page(run_dir: Path) -> None:
    sidecars = _find(run_dir / "extracted" / "files", "scanned.pdf.ocr.txt")
    assert len(sidecars) == 1
    assert sidecars[0].read_text().count("harbour office") == 2


def test_pdf_with_text_of_its_own_is_not_ocred(run_dir: Path) -> None:
    assert len(_find(run_dir / "extracted" / "files", "captioned.pdf")) == 1
    assert _find(run_dir / "extracted" / "files", "captioned.pdf.ocr.txt") == []
