# Changelog

Notable changes to DEIS. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Routine dependency updates are left
out unless they change behaviour or fix a security problem that affects DEIS.

## [Unreleased]

## [0.1.0] - 2027-01-02

First tagged release. DEIS has been developed on `main` since August 2023, so
this is a starting point to follow changes from rather than a list of everything
that is new.

### What DEIS does

- **Download** files from leak sites, with `.onion` addresses always going
  through TOR. Handles single URLs, directory listings (`deis crawl-site`),
  and magnet links and `.torrent` files where the TOR policy allows them.
- **Extract** nested and password-protected archives and Outlook data files, with
  limits against hostile archives, and OCR of images and scanned PDFs.
- **Ingest** the text and metadata into Elasticsearch.
- **Search** in Kibana, JupyterLab or the terminal, and scan for personal
  identifiers, names, credentials, photo locations and near-duplicates.

### Recent changes, if you already use DEIS

- Scanned PDFs with no text of their own are now OCR'd. This is on by default,
  also if your `deis.cfg` lacks the new `ocr_pdf` key. PDFs that are already
  ingested are not revisited. (#121, #122)
- Gotenberg, which renders leaked documents to PDF, no longer has internet
  access, so a tracking pixel in a leaked file can't reveal your address. (#109)
- Ports 3000 (Gotenberg) and 9300 (Elasticsearch transport) are no longer
  published on the host. (#109)
- Root-owned files in the status, log, URL and download directories are handed
  to the right user at start. (#119)

[Unreleased]: https://github.com/reuteras/DEIS/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/reuteras/DEIS/releases/tag/v0.1.0
