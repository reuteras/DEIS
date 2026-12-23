"""Tests for the limits in unpack/start.sh's maybe_ocr_pdf.

The function is lifted out of start.sh (which starts extracting when
sourced) and run in real bash with stand-ins for the config readers and the
PDF tools, so a slow page is a `sleep` instead of a lucky race. tests/e2e
covers the same function with the real tools.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

START_SH = Path(__file__).resolve().parent.parent / "unpack" / "start.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("timeout") is None, reason="needs bash and coreutils' timeout"
)

STUBS = """
set -u
EXTRACT_TIMEOUT_DEFAULT=1800
OCR_PDF_MAX_PAGES_DEFAULT=100
config_true_default() { return 0; }
read_cfg() { return 1; }
config_int() {
    case "$1" in
    extract_timeout) echo "${EXTRACT_TIMEOUT}" ;;
    ocr_pdf_max_pages) echo "${MAX_PAGES}" ;;
    esac
}
log() { echo "[$1] $2"; }
"""

# pdftoppm "renders" page N as the text "page N"; tesseract "reads" it back,
# taking far longer than any timeout used here on the page named SLOW_PAGE.
TOOLS = {
    "file": "echo application/pdf",
    "pdfinfo": 'echo "Pages:           ${PAGES}"',
    "pdftotext": 'printf "%s\\f" "${OWN_TEXT}"',
    "pdftoppm": 'echo "page $2"',
    "tesseract": 'read -r page; [ "${page}" = "page ${SLOW_PAGE}" ] && exec sleep 30; echo "${page}"',
}

# maybe_ocr_pdf counts whole seconds, so a limit can expire up to a second
# early. Three leaves at least two for the pages that are meant to finish.
SHORT_TIMEOUT = 3


@pytest.fixture
def ocr(tmp_path):
    """Runs maybe_ocr_pdf; returns (its log, the sidecar's text or None)."""
    match = re.search(r"^maybe_ocr_pdf\(\) \{\n.*?^\}\n", START_SH.read_text(), re.MULTILINE | re.DOTALL)
    assert match is not None
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in TOOLS.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    pdf = tmp_path / "scan.pdf"

    def run(*, pages=3, slow_page=0, timeout=60, max_pages=100, own_text=""):
        result = subprocess.run(  # noqa: S603 - argv list, no shell
            ["bash", "-c", f'{STUBS}\n{match[0]}\nmaybe_ocr_pdf "$1"', "bash", str(pdf)],  # noqa: S607 - tool from PATH on purpose
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
            env={
                "PATH": f"{tools}:/usr/bin:/bin",
                "PAGES": str(pages),
                "SLOW_PAGE": str(slow_page),
                "EXTRACT_TIMEOUT": str(timeout),
                "MAX_PAGES": str(max_pages),
                "OWN_TEXT": own_text,
            },
        )
        assert result.stderr == ""
        sidecar = Path(f"{pdf}.ocr.txt")
        return result.stdout, sidecar.read_text() if sidecar.exists() else None

    return run


def test_every_page_is_read(ocr):
    log, text = ocr()
    assert text == "page 1\npage 2\npage 3\n"
    assert "timed out" not in log


@pytest.mark.parametrize("slow_page", [2, 3])
def test_timeout_keeps_earlier_pages_and_is_logged(ocr, slow_page):
    """Page 3 is the last one: nothing comes after it to notice the timeout."""
    log, text = ocr(slow_page=slow_page, timeout=SHORT_TIMEOUT)
    assert text == "".join(f"page {page}\n" for page in range(1, slow_page))
    assert f"OCR timed out on page {slow_page} of 3" in log


def test_timeout_on_the_first_page_leaves_no_sidecar(ocr):
    log, text = ocr(slow_page=1, timeout=SHORT_TIMEOUT)
    assert text is None
    assert "OCR timed out on page 1 of 3" in log


def test_zero_means_no_time_limit(ocr):
    """As for every other extract_timeout user: `timeout 0` never expires."""
    log, text = ocr(timeout=0)
    assert text == "page 1\npage 2\npage 3\n"
    assert "timed out" not in log


def test_page_cap_is_logged(ocr):
    log, text = ocr(max_pages=2)
    assert text == "page 1\npage 2\n"
    assert "Only the first 2 of 3 pages" in log


def test_pdf_with_its_own_text_is_left_alone(ocr):
    assert ocr(own_text="real text") == ("", None)
