# DEIS

<p align="center">
  <img src="docs/images/logo.svg" alt="DEIS: Download, Extract, Ingest, Search" width="520">
</p>

## Background

Project to create an automated pipeline with [Docker][doc] and [docker compose][dco] to investigate data from ransomware leaks.

The project started after a friend asked for help investigating if a data leak contained the friends personal information.

This tool can be used to automate all of (or a selection of) the steps below.

- **D**ownload files from a leek site via [TOR][tor]
- **E**xtract files from .rar, .ZIP, .tgz and more with the help of [7-zip][7zz]
- **I**ngest into [Elasticsearch][els] with the [Tika][tik] [pipeline][eap]
- **S**earch via [Kibana][kib] and [JupyterLab][jup] notebooks

### Download

Download files automatically from leek sites using [TOR][tor]. I use a [forked][for] version of [aria2-onion-downloader][aod].

`.onion` URLs go through TOR because nothing else resolves them; everything else is fetched
directly, which is faster and costs nothing in privacy as long as you are on a VPN. Set
**FORCE_TOR**`=true` in *.env* to push everything through TOR anyway.

Before a single URL is queued, a preflight check asks `check.torproject.org` which address it
actually sees, using the same proxy settings the real download would use - a broken proxy
chain does not announce itself, it just quietly downloads in the clear. If the batch contains
a `.onion` URL (or **FORCE_TOR** is set) and that traffic turns out **not** to be leaving via
TOR, nothing is queued at all and the reason is written to `logs/download_errors.log`. A
clearnet-only batch is not blocked - it never wanted TOR - but the exit address is still
printed so you can confirm it is your VPN and not your own. `deis doctor` runs the same check
on demand.

If you already have the file they can be added instead, see below.

#### Magnet links and .torrent files

`deis add-urls` also accepts magnet URIs and URLs pointing at a `.torrent` file. These come
with a real limitation, not a bug: aria2 has no proxy support at all for BitTorrent traffic -
none of its trackers/DHT/peer-exchange options can be routed through TOR or any other proxy,
unlike every HTTP(S)/FTP download above. A BitTorrent download therefore always uses your real
address for its trackers, peers, and the DHT network, regardless of **FORCE_TOR**.

Because of that, a magnet/`.torrent` URL is refused - not silently downloaded unprotected -
whenever this pipeline's TOR policy says it should have been protected: **FORCE_TOR=true**
refuses all of them, and a `.torrent` file hosted on an `.onion` site is refused even without
**FORCE_TOR**, since the BitTorrent download it triggers can't honor the anonymity that hosting
implies. Everything else (magnet links and clearnet-hosted `.torrent` files, on a normal run) is
queued and fetched directly, the same as a plain clearnet URL.

#### Directory-listing leak sites

Some leak sites don't offer one archive to download - just an Apache/nginx "Index of /" (or
similar) page with links to files and subfolders. `deis crawl-site <root-url>` walks that tree
for you: it discovers every file URL under the root and queues them the normal way, so
download/extract/ingest all work unchanged once it's done.

The crawl reuses the exact same TOR-vs-clearnet routing and egress preflight described above
for every listing page it fetches, not just the files at the end - `.onion` roots go through
TOR the same way `add-urls` URLs do. It never follows a link off the root URL's own site (a
different host, port, or scheme) or above its own subtree (an autoindex "Parent Directory"
link included), and it stops after `[crawl] max_depth` listing-page levels or `[crawl]
max_urls` discovered URLs (`deis.cfg`, defaults 10/20000) in case a site's structure is
unexpectedly deep or a listing loops back on itself. Progress shows up in `deis status`/`just
progress` as a "crawl" stage; downloading doesn't start until the crawl finishes.

### Extract

Automated extraction of compressed files with a simple container running [7-zip][7zz].
Extraction is recursive: whatever comes out of an archive is checked again, so an archive
nested inside an archive inside an archive is still found, regardless of its extension -
detection is "try extracting it" rather than a fixed list of extensions, since leak dumps are
full of wrong or missing ones. This continues for up to `max_depth` rounds (`deis.cfg`,
default 6); anything nested deeper than that is left as-is, and files still encrypted after
every password below has been tried are listed in `status/still_encrypted.txt`.

- Run [readpst][res] on [`.pst` and `.ost`][pst] (Outlook Data File, and Outlook's offline cache
  of the same data) files - both share the same underlying format, so both are gated by the
  same `pst`/`pst_archive`/`pst_remove` `deis.cfg` keys.
- `.msg` (a single Outlook message) is left untouched here rather than run through 7-Zip: it
  uses the same OLE/CFBF container format as legacy `.doc`/`.xls`/`.ppt`, which 7-Zip
  recognizes as an archive by content signature regardless of extension, so extracting it would
  shred it into unreadable internal streams instead of a message. It's parsed into searchable
  text by Tika during ingest instead - as are `.eml` and `.mbox`, which are plain text and were
  never touched by extraction in the first place. This isn't purely extension-based: a file's
  first 8 bytes are also checked against the OLE/CFBF magic number, so a legacy Office/Outlook
  document saved under some other extension (found in a real corpus: a `.kli` accounting
  export, byte-for-byte an OLE2 Word document) still gets left whole instead of shredded. PDFs
  are skipped the same way for a different reason: some PDF authoring tools append proprietary
  sidecar data as a small ZIP fragment after the file's own `%%EOF`, which 7-Zip's signature
  scan finds and tries to open as an archive - the real PDF content is unaffected either way,
  but 7-Zip would otherwise report the file as "corrupt".
- A multi-volume RAR set (`foo.part01.rar`, `foo.part02.rar`, ...) only needs its first volume
  extracted - 7-Zip pulls in every sibling volume automatically as long as they're all present
  in the same directory. The other volumes, tried on their own, fail (misleadingly, as "wrong
  password" on every entry - no password fixes a missing volume) and are tracked separately in
  `status/still_multivolume.txt` rather than `still_encrypted.txt`. Once extraction as a whole
  finishes, any of those still sitting in `files/` are checked again: if a sibling volume of the
  same set already succeeded, the file is moved into `extracted/archive/` the same as a directly
  extracted original, rather than being left looking like unfinished work. A set missing a
  volume entirely (never downloaded, for example) stays flagged in `still_multivolume.txt`
  instead - that's a genuinely different, actionable problem from "wrong password".
- If the downloaded files are password protected, set **ZIP_PASSWORD** in *.env*, or add one
  password per line to files in the *passwords* directory - every archive is tried against
  all of them, in order, at every nesting level.
- Per-file results are logged to `logs/unpack.log`.
- Each round of extraction runs in parallel, up to **PARALLELISM** archives at once (set in
  *.env*; defaults to the number of CPU cores available to the container).
- Guards against hostile archives (`deis.cfg`'s `[unpack]` section): an archive is rejected
  before extraction if any entry's path would escape the destination directory (zip-slip), or
  if its declared uncompressed size is over `max_extract_bytes` (default 10 GiB) or its
  compression ratio is over `max_compression_ratio` (default 200x, the shape of a
  decompression bomb) - either way it's left as-is, unextracted, and listed in
  `status/still_unsafe.txt`. A single archive's extraction is also capped at
  `extract_timeout` seconds (default 1800) so one hung `7-Zip`/`readpst` run can't stall the
  pipeline indefinitely.
- OCR for image files (`deis.cfg`'s `ocr`/`ocr_languages`, on by default with `eng`; also
  installed: `swe`) - a scanned passport or invoice saved as a plain image otherwise has
  no searchable text at all. Writes a `<name>.ocr.txt` file next to the image, indexed as its
  own separate document. Scanned PDFs get the same treatment (`ocr_pdf`, on by default, first
  `ocr_pdf_max_pages` pages, default 100), but only when the PDF has no text of its own:
  scanned pages in a PDF that also contains real text are not OCR'd.
- MS Access table export (`deis.cfg`'s `access_export`, on by default) - Tika has no Access
  parser, so a `.mdb`/`.wdb` database otherwise indexes with no searchable text at all despite
  holding real structured data. Every table is exported to a `<name>.<table>.csv` sidecar via
  `mdbtools`, each indexed as its own separate document. `.accdb` (Access 2007+/ACE) is only
  partially supported by `mdbtools`; `.dbf` (dBase) isn't attempted at all.
- Password-cracking for individually password-protected documents (`deis.cfg`'s
  `document_decrypt_office`/`document_decrypt_pdf`, both on by default) - a single encrypted
  `.docx`/`.xlsx`/`.pdf`, as opposed to an encrypted *archive*, is tried against the same
  password list above (`qpdf` for PDF, `msoffcrypto-tool` for Office). A recovered document is
  decrypted in place and searchable as normal, flagged `extraction_status: decrypted` in
  Kibana so it's distinguishable from a document that was never protected; one still stuck
  after every password is flagged `extraction_status: encrypted`, same as an undecryptable
  archive. PDF detection needs one `qpdf` encryption check per PDF (mime type alone can't tell
  an encrypted PDF from an ordinary one, unlike Office's reliable `application/encrypted`
  signal) - turn `document_decrypt_pdf` off if that per-PDF cost isn't wanted.

### Ingest

Ingest files to search into [Elasticsearch][els] with the [attachment processor][eap] enabled. The processor uses Apache [Tika][tik] to extract text from files.

I've incorporated the [docker-elk][del] repository setup and run Elasticsearch and Kibana but have removed Logstash.

Every document carries a `source_chain` field answering "where did this actually come from" -
the original download URL, and the full path of archives it was nested inside (root to leaf),
not just the one level of nesting the extracted-tree path itself happens to reveal by accident.
`source_chain.url` is the root download's URL (empty if unknown - a file added via `deis
add-files` with no live URL, or one extracted before this feature existed); `source_chain.
sha256s`/`filenames`/`archive_types` are each ancestor archive in order, e.g. a PDF found three
archives deep shows all three hops, not just its immediate parent.

Newly indexed and failed files are logged to `logs/ingest.log`; a summary prints at the end of every run.

`.csv` files (`deis.cfg`'s `csv_rows`, on by default) are additionally indexed one document
*per row*, in their own `leakdata-rows-*` index, alongside their normal whole-file document -
Tika's flattened text blob can't answer "which row has my friend's data", a per-row document
with real column names can. Delimiter is auto-detected (`,`/`;`/tab - Swedish locale exports
commonly use `;`); the first row is always treated as a header, so a genuinely header-less
file has its first data row misread as column names - a real corpus turned up both cases:
Swedish debt-collection (`Kronofogden`) exports with real headers (`Personnummer`, `Namn`,
`Belopp`, ...) index perfectly, while large `Quinyx` workforce-scheduling exports (no header
at all) get synthetic-looking column names instead. Exact-match queries
(`row.Personnummer: "<value>"` in Kibana) are fully reliable; a numeric range query is not -
`row`'s `flattened` mapping compares values lexicographically as strings, confirmed live
(`"906"` matches `> "1000"`). Capped at `csv_max_rows` (default 50000) per file, truncation
logged, never silently dropped.

`.xlsx` workbooks get the same treatment (`deis.cfg`'s `xlsx_rows`), parsed stdlib-only
(`zipfile` + `xml.etree.ElementTree`, not `openpyxl` - see `ingest/ingest.py`'s
`parse_xlsx_rows`). Same header-first-row rule as `.csv`. A workbook can have several sheets,
which `.csv` never does - each row carries a `_source_table` field set to the sheet name, so
`row._source_table: "Sheet1"` filters to one sheet, and `row_number` is one sequence across the
whole file rather than resetting per sheet. Capped at `xlsx_max_rows` (default 50000) across all
sheets combined. SQL dumps/SQLite are not handled yet. Every row document also carries a
`columns` field (its own column names) so "which files have a `Personnummer` column" is a
direct aggregation instead of a full corpus scan, and the file's own document gets
`row_count`/`row_columns`/`rows_truncated` once its rows are indexed.

Every document also carries a handful of structural fields, set once at ingest time:
`file_size`, `extension` (lowercased, `(none)` for an extensionless file), `nesting_depth`
(how many archives deep it was found - the same count as `source_chain.sha256s`'s length), and
`sensitive_class` when the file matched one of the sensitive-file signatures below.
`content_truncated` and `mime_mismatch` are set once Tika has run: the first is true when a
document's extracted text hit its own `indexed_chars` cap (`deis.cfg`'s `indexed_chars`,
default 200000 characters, and a separate, larger `indexed_chars_pdf`, default 2,000,000, since
a scanned 300-page PDF's later pages would otherwise silently never be searchable at all); the
second is true when a file's extension disagrees with what Tika detected the content to be -
the pattern that already found the OOXML-shredding bug in item 45, now surfaced as a real field
instead of something you'd have to notice by eye.

Every file is checked against a set of content-signature, name and extension rules and, when
one matches, flagged with a `sensitive_class`: `key_material` (a PEM/PuTTY private key,
`.pem`/`.p12`/`.pfx`/`id_rsa`/...), `credential_store` (a KeePass/1Password/browser password
database, or a Windows SAM/SECURITY registry hive), `config_secrets` (`.env`, `wp-config.php`,
`.netrc`, ...), `remote_access` (`.rdp`/`.ovpn`), `executable` (PE/ELF/Mach-O by magic number,
not just extension - a renamed binary is still caught), `database` (SQLite by magic number,
`.mdb`/`.sql`/...), `disk_image` (`.vmdk`/`.e01`/`.wim`/...), or `ransom_note` (a filename like
`HOW_TO_DECRYPT.txt`, or opening text that reads like one). Magic-number checks run before
name/extension checks, so a KeePass database renamed to `.txt` is still recognized and a
`database.exe` that's really a text file is not.

An RFC 822 message - `.eml`, an mbox message, or one of `readpst`'s numbered files with no
extension at all - gets its headers parsed into an `email` field: `from_addresses`,
`to_addresses`/`cc_addresses`/`bcc_addresses`/`recipients`, `from_domains`, `subject`, `date`,
`message_id`/`in_reply_to`, and `attachment_names`/`attachment_count`. Detection checks the
file's own header block for enough recognizable header names, not just the extension, since
`readpst` output has none. Before that, `unpack` (`deis.cfg`'s `mbox_split`, on by default)
splits a mailbox into one `.eml` per message in a `<name>.messages/` sidecar directory, so each
message becomes its own searchable document instead of one flattened blob per mailbox; and
`mail_attachments` (also on by default) writes each attachment of a message out as its own file
in a `<name>.attachments/` directory, so an attached archive gets extracted and an attached
spreadsheet gets its rows indexed, the same as anything that came out of a zip. `.msg`
(Outlook's OLE format) is not split this way - its attachments stay Tika-inline only.

A JPEG's Exif data also yields `exif.make`/`exif.model`/`exif.software` (what took the photo
and what last wrote the file) and `exif.datetime_original` (when the shutter fired, distinct
from the file's own filesystem `timestamp`), alongside the GPS `location` field `deis geo-scan`
already wrote - all three sourced from the same JPEG bytes in one pass.

### Search

Search can be done with [Kibana][kib] and a [JupyterLab][jup] notebook. The notebook is my [reuteras/container-notebook][con].

`deis search <term>` searches from the terminal, showing a highlighted snippet of the matching
text (via Elasticsearch's own `highlight` API) alongside each filename, not just a bare list of
matches - a capped table of 20 by default, or every match as CSV (`filename`, `sha256`,
`snippet`, `link`) via `--output <file>.csv`.

Every document is tagged with a detected `language` (`english`/`swedish`/`unknown`, via a
stopword-presence heuristic run server-side at ingest time) - filterable in Kibana, and used
by the notebook's word cloud to pick the right stopword list automatically instead of needing
it set by hand.

`deis pii-scan` fills each document's `pii` field with the personal identifiers found in its
text - Swedish personnummer/samordningsnummer, organisationsnummer, bankgiro/plusgiro,
Norwegian fødselsnummer, Finnish henkilötunnus, IBANs and card numbers (each validated against
its own checksum, so a random run of digits is not reported), Danish CPR-nummer (shape only -
its checksum was abolished in 2007), plus emails and phone numbers. `pii.personnummer_normalized`
additionally rewrites every personnummer/samordningsnummer found to its canonical 12-digit form
(`YYYYMMDDNNNN`), so `800101-1234` and `19800101-1234` pivot to the same value in Kibana instead
of looking like two different people. Values are stored **in full**, not masked: finding every
document that mentions one specific person is the question this tool exists to answer, and that
needs the actual value to pivot on. Treat the index accordingly - it is as sensitive as the dump
it came from.

`deis pii-report` lists what a prior `pii-scan` already found, without rescanning anything -
a capped preview table by default (filenames shortened to their basename, values truncated,
just for a quick look), or the full result set as CSV via `--output <file>.csv`.

`deis entity-scan` fills each document's `entities` field with named entities found in its
text - people, organizations, and locations - via spaCy's trained NER models
(English/Swedish; documents in another language are skipped rather than guessed at). `deis
entity-report` lists what a prior `entity-scan` already found, same shape as `pii-report`.

`deis secret-scan` fills each document's `secrets` field with credentials found in its text -
private-key headers, AWS/GitHub/Slack/Google API tokens, JWTs (validated by decoding their own
header), `user:password@host` URLs, and `password = ...`-style assignments (unvalidated, a
lead rather than proof, the same as `pii`'s phone numbers) - and its `artifacts` field with
infrastructure and identity signal: IPv4/IPv6 addresses (split into `ipv4_addresses`, public,
and `private_ipv4_addresses`), UNC paths, usernames lifted from `C:\Users\<name>`/
`/home/<name>` paths and `DOMAIN\user` references, hostnames from URLs, `.onion` addresses,
and Bitcoin addresses (base58check/bech32 validated, so a random string isn't reported). `deis
secret-report` lists what a prior scan already found - credentials by default, or `--artifacts`
for the infrastructure/identity fields - same capped-table-or-CSV shape as `pii-report`.

`deis dedupe-scan` groups near-identical documents (the same template letter, a monthly report
with one number changed) into `duplicate_cluster`, using a SimHash fingerprint rather than the
exact sha256 match that ingest already deduplicates on. Documents with no alphabetic words at
all - pure numeric or tabular exports - have nothing to compare and are reported as skipped
rather than being grouped together.

`deis inventory` prints the per-extension corpus check `docs/IMPROVEMENTS.md` asks you to run
before building any new extractor: document count, total size, how many have no searchable text
at all after Tika (where a new extractor would actually pay off), how many hit their
`indexed_chars` cap, and what Tika thinks the content really is - plus a breakdown of
`sensitive_class` values seen and how many extension/content mismatches exist. `--top N`
controls how many extensions are listed (default 40); `--output <file>.csv` writes the full
per-extension table instead.

`deis subject <value>` answers "is this person in the dump" as one command: it detects whether
`<value>` is a personnummer, an email address, or a name/phrase, then checks every place that
kind of value can appear - `pii.personnummer_normalized`/`pii.emails`, a content phrase match,
`entities.persons`, `artifacts.usernames`, mail headers, and an exact cell match in the
`leakdata-rows-*` index - and reports, per document, which of those matched. A capped table by
default, or every match as CSV via `--output <file>.csv`.

`deis watchlist <file>` runs the same lookup `subject` does for one term, for every line in
`<file>` (one name/identifier per line, `#` comments and blanks skipped) - the shape a victim
organization hands over ("are any of these employees in it?"). Prints how many of the list's
terms were found and how many documents each matched; `--output <file>.csv` writes every
(term, document) pair; `--tag` additionally records each matched term into that document's
`watchlist_hits` field so Kibana can filter on it directly.

`deis search <term> --fuzzy` tolerates spelling differences (Elasticsearch's own edit-distance
matching) - useful for a name you only know how to pronounce. `deis search <term> --rows`
searches the `leakdata-rows-*` index instead - an exact match against any column's value in a
parsed `.csv`/`.xlsx` row, showing the whole row and a link to its source file.

`deis report --html <file>.html` writes a self-contained case report: the pipeline funnel, what
could not be processed, and counts (never document content or found values) from every scan
that has run - personal identifiers, entities, credentials, infrastructure, email volume,
languages, and a watchlist's results if one was run. Meant for handing to the affected person
or to legal without handing over the dump itself.

### Dashboards

Beyond the original **Leaked data** overview and **Photo locations** map, Kibana ships with:

- **Subject lookup** - pick a personnummer, email, name or username in the controls at the top
  and every panel narrows to documents that mention them. The dashboard equivalent of `deis
  subject`.
- **Personal data** - counts per identifier type, the most-mentioned personnummer and
  organisationsnummer, email domains, and where in the corpus personal data concentrates.
- **Entities** - word clouds of people, organizations and locations, and which organizations
  are mentioned alongside the most distinct people.
- **Email** - senders, recipients, sender domains, message volume over time, subjects and
  attachment names.
- **Secrets and sensitive files** - which credential types were found, the sensitive-file
  classes present, and the infrastructure a dump reveals (servers, shares, accounts, hostnames,
  `.onion` addresses, Bitcoin addresses).
- **Corpus triage** - extensions by volume, which formats have the highest no-text rate (where
  a new extractor is needed), extension/content mismatches, truncated documents, and the column
  names available across every parsed spreadsheet.
- **Timeline** - how old the data is, by document creation/modification dates, filesystem
  mtime, mail dates, and photo capture times.
- **Ingest health** - every ingest run's reconciliation counts over time, and how far each
  post-ingest scan (PII, entities, secrets, language, dedupe) has got.

These are generated, not hand-built: `setup/dashboards.py` builds them as code and writes them
into `setup/export.ndjson`, which `deis run --only setup` imports the same way it always has.
Edit `setup/dashboards.py` and run `just dashboards` to regenerate after a change; `just test`
(and CI) fails if the checked-in `export.ndjson` doesn't match what the generator would produce,
so the two can't silently drift apart. A dashboard edited by hand in Kibana keeps those edits
until the next regeneration overwrites it - true only for the dashboards this script owns
(matched by a stable id derived from their title); the original hand-exported objects (the
**Leaked data** dashboard, the plain saved searches, the data views, the photo map) are left
untouched.

### Known limitations and planned work

Known gaps and the backlog of planned improvements are documented in
[docs/IMPROVEMENTS.md](docs/IMPROVEMENTS.md). Worth reading before trusting a result:
it explains what the pipeline currently does not extract or detect.

## Requirements

You must increase the RAM that Docker can use to 18 GB or more. If you don't want to raise it
that high - for example when working with a small dump - lower **ES_JAVA_OPTS** in *.env*
instead (default `-Xms2g -Xmx16g`).

## Install and configure

Download the repository from GitHub and change to the new directory.

```bash
git clone https://github.com/reuteras/DEIS.git
cd DEIS
```

First we need to create the virtual environment and install Python packages.

```bash
uv sync --dev
```

Configure DEIS by running:

```bash
uv run deis init
```

Look through the created *.env* and *deis.cfg* files and update as needed.

Add a list of URLs (one per line) for files to download to a file in the *urls* directory. If
the site only offers a directory listing rather than files to download directly, use `deis
crawl-site <root-url>` instead (see below) to discover its file URLs first. If you already have
the files downloaded look for the `add-files` subcommand of `./bin/deis`.

`.onion` URLs are downloaded over TOR and everything else is downloaded directly, which is
much faster. Set **FORCE_TOR=true** in *.env* to send every download through TOR instead.

Setup Elasticsearch and Kibana by which will start a configuration container and dependent containers.

```bash
uv run deis setup
```

### New releases

To be notified of new versions, choose **Watch** > **Custom** > **Releases** on the
[GitHub page](https://github.com/reuteras/DEIS). What changed is in [CHANGELOG.md](CHANGELOG.md);
read it before you update.

## Run all steps

To run all steps in **DEIS** run.

```bash
uv run deis run
```

Monitor progress by running the command below or visit [http://127.0.0.1:8081](http://127.0.0.1:8081).

```bash
just progress
```

Press CTRL-C to exit the progress display.

The following web services are available. All of them listen on 127.0.0.1 only, so they are
not reachable from other machines on your network:

- [http://127.0.0.1:8081/](http://127.0.0.1:8081/) - **Start here.** Pipeline status (download/
  extract/ingest), funnel counts, still-encrypted/corrupt/unsafe counts, the latest ingest run,
  and links to the other services below. Comes up as soon as the `web` container starts - it
  doesn't wait for extraction or ingest to finish - and refreshes itself every 30 seconds.
- [http://127.0.0.1:5601/](http://127.0.0.1:5601/) - Elastic/Kibana
- [http://127.0.0.1:8080/](http://127.0.0.1:8080/) - AriaNg
- [http://127.0.0.1:8081/file/<sha256>](http://127.0.0.1:8081/file/) - Download file based on sha256
- [http://127.0.0.1:8081/convert/<sha256>](http://127.0.0.1:8081/convert/) - Convert file to PDF (if possible) and download file based on sha256
- [http://127.0.0.1:8081/view/<sha256>](http://127.0.0.1:8081/view/) - Preview a file and download the original
- [http://127.0.0.1:8888/](http://127.0.0.1:8888/) - JupyterLab, log in with the **JUPYTER_TOKEN** from *.env*

## Only run a subset of the steps

### Only run ingest

If you already have the files available you can skip the download and extraction steps and only ingest the files to Elasticsearch. The files must be in the directory *extracted* or you have to update *deis.cfg*.

```bash
uv run deis run --only ingest
```

### Skip download, using files you already have

If the original URLs are dead but you have the files some other way (a colleague's copy, a
different mirror, ...) and still want them extracted and OCR'd as usual, `bin/deis add-files`
copies them into *files/* and marks the download stage as done, so the pipeline picks up from
extraction. It accepts one or more files and/or directories (directories are searched
recursively), so a shell glob like `bin/deis add-files /path/to/*.rar` works too:

```bash
uv run deis add-files <file-or-directory> [file-or-directory ...]
uv run deis run --only extract
uv run deis run --only ingest
```

`run --only ingest` doesn't need to be re-run after every extraction batch once the `ingest`
container is up: it isn't a one-shot job, it's a long-lived process that polls every 30 seconds
for `status/extract_done` and starts `ingest.py` itself as soon as that marker appears
(`ingest/start.sh`). So if `ingest` is already running from an earlier `bin/deis run` or
`bin/deis run --only ingest`, a fresh `bin/deis run --only extract` is enough on its own -
ingestion picks up automatically once extraction finishes.

`bin/deis status` (or `just progress`, or the web dashboard) tracks `extract` and `ingest`
through four states: `waiting` (nothing to do yet) -> `pending` (the prior stage is done and
this one is ready, but hasn't actually started working) -> `running` (actively extracting/
ingesting right now - `unpack/start.sh` and `ingest/start.sh` touch `status/extracting`/
`status/ingesting` right before they start the real work, the same way `download.sh` touches
`status/running`) -> `done`. If `ingest` sits at `pending` rather than moving to `running`,
that usually means the `ingest` container was never started - check with `docker compose ps
ingest` and start it with `bin/deis run --only ingest` if it's missing.

## Command-line interface

`bin/deis` wraps most of the above into a single command (requires `just venv` to have been
run once, so `.venv` exists):

```bash
deis init            # bootstrap .env and deis.cfg if they don't exist yet
deis doctor          # preflight checks: Docker, memory, Elasticsearch/Kibana, containers
deis build           # build every container image (docker compose build), before setup or run
deis setup           # alias for 'run --only setup': start the setup container and follow its logs until it exits
deis run             # start the full pipeline (docker compose --profile deis up -d)
deis run --only ingest   # or just one stage: setup, download, extract, or ingest
deis add-urls <url>  # queue a URL (or a file of URLs) for download, with validation
deis crawl-site <root-url>  # discover a directory-listing site's file URLs before download (see below)
deis add-files <path> [path ...]  # copy already-downloaded files in, skipping the download stage
deis status          # snapshot of pipeline stage state and funnel counts
deis search <term>   # search indexed content from the terminal, highlighted snippets (see below)
deis report          # what was found, what could not be processed
deis pii-scan        # detect personal identifiers in indexed content (see below)
deis pii-report      # list what pii-scan already found (see below)
deis entity-scan     # extract named entities (people/orgs/locations) from indexed content (see below)
deis entity-report   # list what entity-scan already found (see below)
deis dedupe-scan     # cluster near-duplicate documents (see below)
deis dedupe-report   # list what dedupe-scan already found, by cluster (see below)
deis geo-scan        # extract GPS coordinates and camera/capture metadata from JPEG EXIF data (see below)
deis geo-report      # list what geo-scan already found, with the nearest big city (see below)
deis secret-scan     # detect credentials and infrastructure/identity artifacts (see below)
deis secret-report   # list what secret-scan already found (see below)
deis inventory        # per-extension corpus check: volume, no-text rate, truncation (see below)
deis subject <value>  # everything about one person/identifier, from every scan and index (see below)
deis watchlist <file>  # check a file of names/identifiers against the corpus (see below)
deis archive <dir>   # archive this case for later restore (see below)
deis restore <dir>   # restore a case archived with 'deis archive'
deis clean           # wraps 'just clean' behind a confirmation prompt
deis reset           # wraps 'just dist-clean' behind a confirmation prompt (deletes evidence)
```

A full run from a clean checkout:

```bash
just venv
uv run deis init
uv run deis build   # optional - setup/run build images on demand too, this just does it upfront
uv run deis setup
uv run deis run
```

Then monitor [http://127.0.0.1:8081](http://127.0.0.1:8081) until the process is done. Afterwards run:

```bash
uv run deis language-scan
uv run deis pii-scan
uv run deis entity-scan
uv run deis dedupe-scan
uv run deis geo-scan
uv run deis secret-scan
```

To save the reports from the scans:

```bash
uv run deis pii-report --output logs/pii-report.csv
uv run deis entity-report --output logs/entity-report.csv
uv run deis dedupe-report --output logs/dedupe-report.csv
uv run deis geo-report --output logs/geo-report.csv
uv run deis secret-report --output logs/secret-report.csv
uv run deis secret-report --artifacts --output logs/artifact-report.csv
```

`bin/deis pii-scan` is a post-pass, run after ingest: it fetches each document's already
Tika-extracted text and looks for Swedish personnummer/samordningsnummer, emails, phone
numbers, IBANs and card numbers, validating each numeric one against its real
checksum before counting it (so a random 9- or 10-digit number in a spreadsheet isn't reported
as a personnummer just because it has the right shape). Results land in each document's `pii`
field, searchable in Kibana or via `bin/deis search`, and the "Leaked data" dashboard has a
"Documents with personal identifiers" panel. Only unscanned documents are processed by
default; pass `--rescan` to redo everything (for example after upgrading the detectors).
Checksum validation cuts false positives sharply but doesn't eliminate them entirely - a
personnummer or card number match still only needs to satisfy a 1-in-10 chance by coincidence,
so treat a `pii-scan` hit as a strong lead worth checking, not absolute proof.

`bin/deis dedupe-scan` clusters near-duplicate documents - mail threads, template letters, and
recurring monthly reports that share most of their content without being byte-identical (exact
sha256 dedup, always on, only catches files that are byte-for-byte the same). Uses SimHash: a
64-bit fingerprint per document such that near-identical text produces a small Hamming distance
between fingerprints. Unlike `pii-scan`/language detection, this always recomputes the whole
corpus on every run (whether two documents cluster together depends on every other document
too, not just themselves) - pass `--max-distance` to loosen or tighten how similar two
documents need to be (default 10 of 64 bits). Results land in each clustered document's
`duplicate_cluster` field (the representative member's sha256), and the "Leaked data"
dashboard has a "Near-duplicate clusters" panel, sorted so each cluster's members sit together.

`bin/deis dedupe-report` lists what a prior `dedupe-scan` already found, aggregated by cluster
rather than one row per document - a table of the largest clusters by default (cluster size is
itself a signal: a large one is usually a mass-distributed template, a search/scan hit count is
inflated by near-duplicate copies unless counted by cluster instead of by document), or every
cluster member as CSV via `--output <file>.csv`.

`bin/deis geo-scan` extracts GPS coordinates from JPEG EXIF data - real camera/phone photos in a
leak dump often carry them, including phone photos of paper documents, where the coordinate is
where the photo was taken, not the site the document describes. Only Tika/`file`-detected
`image/jpeg` documents without a `location` field are processed by default; pass `--rescan` to
redo every JPEG. Results land in each matched document's `location` field (a real Elasticsearch
`geo_point`), and a separate "Photo locations" dashboard has a map plotting them - each point
links straight to the document. That map's basemap tiles come from Elastic Maps Service (a
cloud service, not something this otherwise fully self-hosted stack talks to by default) -
`deis.cfg`'s `[maps] use_elastic_map_data` opts in explicitly; `deis run --only setup` applies
whichever setting is current every time it runs.

`bin/deis geo-report` lists what a prior `geo-scan` already found, enriched with the nearest
city of at least 100,000 people to each point (a local, vendored lookup - see `bin/cities.tsv` -
not a network call) for a human-readable sense of place without needing to open the map, or
every match (including the raw lat/lon) as CSV via `--output <file>.csv`.

This project's normal model is one instance per case, with Elasticsearch wiped and the stack
recreated for the next one - `bin/deis archive <destination>` preserves a fully-processed case
instead, so it can be reopened later exactly as it was: an Elasticsearch snapshot of
`leakdata-*`/`deis-ingest-runs` (Elasticsearch's own supported backup mechanism - a raw copy of
its data volume is explicitly unsupported and unreliable, even with the container stopped),
every Kibana saved object (not just the fixed set `deis setup` bakes in - any dashboards/
searches built during analysis too), a `docker save` of every container image this case's
`docker-compose.yml` uses (so a restore months later doesn't depend on rebuilding from
Dockerfiles or re-pulling from a registry that may have moved on), and `extracted/`/`status/`
themselves (the actual files - Elasticsearch only holds Tika-extracted text and metadata, not
the originals the web viewer opens), every service's container logs as plain text (a reference
for later, never read back by `restore`), and `.env`'s own secrets - a deliberate choice, not a
default: the dump itself is far more sensitive than these local stack credentials, and an
archive handled with the same care as the dump makes restoring a single self-contained step on
a fresh checkout - `just venv` (for `bin/`'s own dependencies), then `bin/deis restore
<archive>` alone, no separate `deis init` needed first. Reports whether the restored funnel
counts (unique files, Elasticsearch document count) match what was recorded at archive time.

Shell completion for subcommands (and `run --only`'s choices) is available for bash and zsh:

```bash
# Bash - add to ~/.bashrc to persist:
eval "$(bin/deis completion bash)"

# Zsh - add to ~/.zshrc to persist, or drop into a directory already on $fpath:
eval "$(bin/deis completion zsh)"
```

## Development

The per-service scripts (`web/app.py`'s path validation, `ingest/ingest.py`'s hashing/dedup
logic, `bin/pathfix.py`'s hashing) have a test suite under `tests/`, run with:

```bash
just test
```

This also runs `ruff check`/`ruff format --check`. CI runs the same checks on every push and
pull request (`.github/workflows/tests.yml`).

### Making a release

Add notable changes to `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) in the pull request that
makes them. Release when there is something users should know about: a new feature, a fix, a
security fix, or a change they have to act on.

1. In a pull request, move the unreleased entries to a new `## [X.Y.Z] - YYYY-MM-DD` section,
   update the links at the bottom, set the same `version` in `bin/pyproject.toml` and run `uv lock`.
2. When it is merged and the checks on `main` are green, publish that section as the release notes:

```bash
git switch main && git pull
version=X.Y.Z
awk -v v="$version" '/^## \[|^\[/ {p = index($0, "## [" v "]") == 1; next} p' CHANGELOG.md > /tmp/deis-notes.md
cat /tmp/deis-notes.md   # check it before publishing
gh release create "v$version" --target "$(git rev-parse HEAD)" --title "v$version" --notes-file /tmp/deis-notes.md
```

Releases are immutable: a published tag can't be moved or reused, so a mistake is fixed in a new
version.

## Search tips

Disable collection by Elastic by opening [http://127.0.0.1:5601/app/management/kibana/settings](http://127.0.0.1:5601/app/management/kibana/settings), click on **Global Settings** and scroll down and click **off** on **Share usage with Elastic**.

Files are added to elastic with timestamp from the filesystem. Search in discovery with absolute time range from *Jan 1, 1970 @ 00:00:00.000* to *now*.

A quick overview of the data is available in the dashboard named **Leaked data**.

To only search a for data already in elastic you can use **docker compose up -d** as start command.

Stop all services with **docker compose --profile deis down**.

**highlight.max_analyzed_offset** is set for you by the setup container, both in the index
template for future indices and directly on the existing one - no manual step needed.

If you get an error about **search.max_async_search_response_size**, open the developer
console at [http://127.0.0.1:5601/app/dev_tools#/console](http://127.0.0.1:5601/app/dev_tools#/console)
and execute:

```txt
PUT _cluster/settings
{
  "persistent": {
    "search.max_async_search_response_size": "50mb"
  }
}
```

## Based on

This project uses several open source tools in combination. A list below and please submit an issue if I have missed any:

- [docker-elk][del]
- [aria2-onion-downloader][aod] which uses [AriaNg][maa]
- Apache [Tika][tik]
- [readpst][res]
- [Tor][tor]
- The whole ELK-stack by [Elastic.co][eco]
- [Jupyterlab][jup]

- Monitor [mayswind/AriaNg][maa] for new releases.

  [7zz]: https://www.7-zip.org/
  [aod]: https://github.com/sn0b4ll/aria2-onion-downloader
  [con]: https://github.com/reuteras/container-notebook
  [del]: https://github.com/deviantony/docker-elk
  [dco]: https://docs.docker.com/compose/
  [doc]: https://www.docker.com/
  [eap]: https://www.elastic.co/guide/en/elasticsearch/reference/current/attachment.html
  [eco]: https://www.elastic.co/
  [els]: https://www.elastic.co/elasticsearch/
  [for]: https://github.com/reece394/aria2-onion-downloader
  [jup]: https://github.com/jupyterlab/jupyterlab
  [kib]: https://www.elastic.co/kibana
  [maa]: https://github.com/mayswind/AriaNg
  [pst]: https://support.microsoft.com/en-au/office/introduction-to-outlook-data-files-pst-and-ost-222eaf92-a995-45d9-bde2-f331f60e2790
  [res]: https://linux.die.net/man/1/readpst
  [tik]: https://tika.apache.org/
  [tor]: https://www.torproject.org/
