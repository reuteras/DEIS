"""Builds the fixtures for the unpack and ingest end-to-end tests.

Generated at test time instead of committed, so the repo never carries a
decompression bomb or a zip-slip archive of its own. Standard library only,
apart from 7-Zip for the password-protected archives (Python's zipfile can
read encrypted zips but not write them) - run inside the unpack image, where
/7zz is the same 7-Zip build unpack/start.sh itself uses.

The one committed input is scanned-text.png: an image of text needs a font
renderer to make, which the image doesn't have. It reads "Scanned invoice" /
"for the harbour office".

Writes into OUTDIR:

    files/        one fixture per case, the unpack container's /files
    manifest.json fixture name -> sha256 (unpack moves the originals away,
    and the still_*.txt status files record sha256s)

The password that opens known-password.zip comes from E2E_KNOWN_PASSWORD:
run.sh generates it per run and writes it into the password list unpack
reads, so this script never stores it anywhere itself.

Usage: E2E_KNOWN_PASSWORD=... python3 make_fixtures.py OUTDIR [PATH_TO_7ZZ]
"""

import hashlib
import io
import json
import os
import secrets
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

NESTED_MARKER = "DEIS-E2E-NESTED-MARKER"
PROTECTED_MARKER = "DEIS-E2E-PROTECTED-MARKER"
# Far over unpack's default max_compression_ratio (200x): zeros deflate to
# roughly 1/1000 of their size.
BOMB_BYTES = 32 * 1024 * 1024
SCANNED_TEXT_PNG = Path(__file__).resolve().parent / "scanned-text.png"


def _zip_bytes(entries: dict[str, bytes], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _tar_gz_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def nested() -> bytes:
    """zip -> tar.gz -> zip -> text file: four extraction rounds, since 7-Zip
    unwraps the .gz and the .tar inside it as two separate steps."""
    deepest = _zip_bytes({"secret-note.txt": f"{NESTED_MARKER}\n".encode()})
    middle = _tar_gz_bytes({"deepest.zip": deepest})
    return _zip_bytes({"inner.tar.gz": middle})


def zip_slip() -> bytes:
    return _zip_bytes({"../../escaped-by-zip-slip.txt": b"must never be written outside the destination\n"})


def bomb() -> bytes:
    return _zip_bytes({"zeros.bin": bytes(BOMB_BYTES)})


def corrupt() -> bytes:
    """A real archive cut off halfway: random (incompressible) content, so the
    cut lands inside the compressed data, and no central directory."""
    whole = _zip_bytes({"random.bin": os.urandom(256 * 1024)}, zipfile.ZIP_STORED)
    return whole[: len(whole) // 2]


def scanned_pdf(png: bytes, caption: str = "") -> bytes:
    """A two-page PDF with nothing but the PNG on each page, like a scanner
    produces: no text for any parser to find, unless there is a caption. PDF's FlateDecode understands PNG's row
    filters (Predictor 15), so the pixel data is embedded as it is."""
    width = height = 0
    pixels = b""
    offset = 8  # past the PNG signature
    while offset < len(png):
        length, kind = struct.unpack(">I4s", png[offset : offset + 8])
        data = png[offset + 8 : offset + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", data)
            if (depth, color, interlace) != (8, 0, 0):
                raise ValueError("scanned-text.png must be 8-bit grayscale, not interlaced")
        elif kind == b"IDAT":
            pixels += data
        offset += length + 12

    drawing = f"q {width} 0 0 {height} 0 0 cm /Im0 Do Q".encode()
    if caption:
        drawing += f" BT /F1 12 Tf 5 5 Td ({caption}) Tj ET".encode()
    page = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents 4 0 R "
        f"/Resources << /XObject << /Im0 5 0 R >> "
        f"/Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>"
    ).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>",
        page,
        f"<< /Length {len(drawing)} >>\nstream\n".encode() + drawing + b"\nendstream",
        f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceGray "
        f"/BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 1 "
        f"/BitsPerComponent 8 /Columns {width} >> /Length {len(pixels)} >>\nstream\n".encode()
        + pixels
        + b"\nendstream",
        page,
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{start:010d} 00000 n \n".encode() for start in offsets)
    return pdf + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def encrypted(seven_zip: str, password: str, marker: str) -> bytes:
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "protected-note.txt"
        source.write_text(f"{marker}\n")
        target = Path(work) / "out.zip"
        subprocess.run(  # noqa: S603 - argv list, no shell
            [seven_zip, "a", "-tzip", "-mem=AES256", f"-p{password}", str(target), str(source)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return target.read_bytes()


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    outdir = Path(argv[1])
    seven_zip = argv[2] if len(argv) == 3 else (shutil.which("7zz") or "/7zz")
    known_password = os.environ.get("E2E_KNOWN_PASSWORD", "")
    if not known_password:
        print("E2E_KNOWN_PASSWORD must be set (run.sh does this)", file=sys.stderr)
        return 2

    scanned = SCANNED_TEXT_PNG.read_bytes()
    fixtures = {
        "nested.zip": nested(),
        "zip-slip.zip": zip_slip(),
        "bomb.zip": bomb(),
        "corrupt.zip": corrupt(),
        "known-password.zip": encrypted(seven_zip, known_password, PROTECTED_MARKER),
        # Never written anywhere, so unpack cannot know it.
        "unknown-password.zip": encrypted(seven_zip, secrets.token_hex(16), "never readable"),
        "scanned.png": scanned,
        "scanned.pdf": scanned_pdf(scanned),
        "captioned.pdf": scanned_pdf(scanned, caption="real text"),
    }

    files = outdir / "files"
    files.mkdir(parents=True, exist_ok=True)

    manifest = {}
    for name, data in fixtures.items():
        (files / name).write_bytes(data)
        manifest[name] = hashlib.sha256(data).hexdigest()
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
