# DEIS improvement backlog

## How to read this

An audit of all four DEIS stages plus the operator experience, written as a prioritized
backlog. Item numbers are stable: they are referenced from commit messages and from the
sections below, so fixed items keep their number rather than being renumbered away.

Open items come first, grouped by stage (D/E/I/S), then cross-cutting items, then suggested
sequencing and how to verify a fix. Fixed items are listed at the end as a quick-scan table
with the commit that fixed each one.

This file used to also carry a full prose write-up per fixed item - what was wrong, what was
done, and how it was verified - which grew to around 800 lines and made the open items, the
part anyone actually needs to act on, hard to find. Those write-ups were removed once the
work landed rather than deleted outright: each fix's own commit message carries the same
reasoning, and the write-ups themselves are still in this file's history
(`git log -p -- docs/IMPROVEMENTS.md`). Start from the commit hash in the table.

Effort is rough: **S** = an afternoon, **M** = a few days, **L** = a project.

New work is tracked as GitHub issues rather than added here; this file keeps the history of
items 1-59 that commits refer to.

## Context

DEIS is a docker compose pipeline for investigating ransomware leak dumps:
**D**ownload over TOR → **E**xtract archives → **I**ngest into Elasticsearch via Tika →
**S**earch in Kibana and JupyterLab. It is meant to be usable by people who are not
developers, and it handles stolen data containing other people's personal information.

Two properties should drive prioritization, because they follow from what the tool is:

1. Silent data loss is the worst failure mode. Someone asking "does this leak contain my friend's personal data?" gets a wrong answer if a file was skipped and nobody noticed.
2. The data is toxic and the operator may be a target, so defaults matter more here than in a normal side project.

## Reconciliation

There is no fixed test corpus in this repo, so absolute counts are not reproducible and are
deliberately not recorded here - they changed on every run and went stale immediately. What
should hold on any healthy run is the shape:

```text
files on disk  →  unique sha256  →  markers  →  documents in Elasticsearch
on disk but not in Elasticsearch:  0
in Elasticsearch but not on disk:  0
```

Far fewer documents than files is normal and not a loss: the document id **is** the sha256, so
identical files collapse into one document. `deis status` prints the funnel and `deis report`
the last run's breakdown; the ingest summary prints most of it at the end of every run.

## Open items

### E — Extract

#### 21. More extractors (OCR, email beyond PST, MS Access table export, password-cracking for individually-encrypted documents, and `.csv`/`.xlsx` as rows done - see "Already fixed"; the rest is speculative, data-dependent future work - not queued)

Everything remaining here was scoped down deliberately rather than left open by oversight:
building a parser for a format this corpus doesn't actually contain is pure speculative
effort, and the pattern established for `.xlsx` (check the real corpus for real files of the
format *first*, only build if it's actually there in meaningful volume - see `4182a6f`'s
commit message) applies to all of it. When starting on a new dump, check for real instances of
each of these before spending any effort - `find extracted/files -iname '*.<ext>'`, plus a
magic-byte spot-check for anything whose extension alone is unreliable (the way `.db` turned
out to be almost entirely `Thumbs.db`, not SQLite, in item 21's `.xlsx` round). If a format
shows up in real volume, build its parser then, following the same
row-index/security-hardening/real-corpus-verification shape `parse_csv_rows()`/
`parse_xlsx_rows()` already established:

- **SQL dumps and SQLite as rows**: same value proposition as `.csv`/`.xlsx` - one document
  per record instead of one flattened text blob per file - but zero real instances of either
  were found in the corpus checked when `.xlsx` shipped (0 `.sql` files; 0 real SQLite
  databases despite 1,622 `.db`-extension files, all `Thumbs.db`). SQL dumps specifically also
  carry a real scope decision to make first if they do show up: MySQL-style `INSERT INTO`
  statements alone, or also Postgres's default `COPY ... FROM stdin` block format (roughly
  doubles the parser's size/risk - pg_dump doesn't emit `INSERT` by default at all, so
  `INSERT`-only coverage would miss a plain `pg_dump` output entirely).
- **Disk and VM images**: `.vmdk`, `.vhdx`, `.E01`, raw `.dd`.
- **Mobile backups**, `.iso`/`.wim`, mail-server maildirs.
- **dBase (`.dbf`)**: deferred alongside MS Access support (see "Already fixed") - `mdbtools`
  doesn't parse dBase at all, it's a wholly different container format, and would need its own
  tool.

### S — Search

#### 32. Entity extraction - names, organisations, locations (done - see "Already fixed")

Names, organisations and locations as structured fields turn the corpus from a text blob into
something pivotable - real named-entity recognition (NER), not the regex/heuristic approach
items 18/31 use for archive safety and PII, since there is no checksum or fixed shape to
validate a person's name against. This was deliberately not attempted until the dependency
decision it was blocked on was settled: spaCy (trained per-language NER models) vs.
Elasticsearch's own inference API (a hosted model uploaded via Eland, a separate ML toolchain
outside this project's docker-compose pattern). Raised explicitly rather than picked
unilaterally, per this project's minimize-dependencies posture - spaCy was chosen. See
"Already fixed" below for the implementation and real-corpus verification.

## Suggested sequencing

Every actionable item in this backlog is done: PII detection (31), OCR (the highest-value part
of 21), language detection and entity extraction (32), near-duplicate clustering (33), the CLI,
42 (preflight TOR leak test), 40 (log-ingest scaffolding), 10 (unpinned fetches), 46
(provenance/lineage tracking), 36 (result quality), structural/sensitive-file fields and Nordic
identifier detection (47/48), credential and infrastructure-artifact detection (49/52), email
structure and attachment extraction (50), Exif device/capture metadata (51), row column
inventory (53), the `inventory`/`subject`/`watchlist` subcommands and generated dashboards
(54-59). What's left in "Open items" above (the rest of 21) is deliberately deferred as
speculative, data-dependent future work, not queued - see item 21's own write-up for why, and
what to check before picking any of it up.

## Decided, not open

Recording these so they are not re-litigated later:

- **PII is stored in full, not masked.** `deis pii-scan` writes complete personnummer, IBANs
  and card numbers into each document's `pii` field. Masking would make the index safer to
  hand around, but "does this leak contain this specific person's data" is the question the
  tool exists to answer, and answering it means pivoting on the actual value. The index is
  therefore as sensitive as the dump itself and should be treated that way.
- **`attachment.content` has no per-language sub-fields.** The `.english`/`.swedish` analyzed
  copies added with item 32 were measured with the `_disk_usage` API on a real index: 20.3%
  each, against 20.5% for the base field - they tripled content indexing and accounted for
  ~41% of the whole index, for stemming that buys little on a corpus item 32 found to be
  largely Portuguese. Removed. The `language` keyword field, which is what the notebook and
  the Kibana filter actually use, costs nothing by comparison and stays. Note that dropping
  them only affects indices created afterwards - Elasticsearch cannot remove a field from an
  existing mapping, so an index built before this keeps paying for them until it is rebuilt.
- **Logstash is gone.** It had a compose profile but nothing ever fed it - `ingest.py` writes
  to Elasticsearch directly - and its remaining justification, the optional extensions in
  `extensions/`, went with item 40. Removed along with its Elasticsearch account and role.

## Verification approach

- `tests/e2e/` (`just test-e2e`, and CI's `unpack-e2e` job) runs the real unpack container
  against hostile archives generated at test time - nested zip → tar.gz → zip, zip-slip,
  decompression bomb, truncated archive, known and unknown passwords - and checks that each
  one is either extracted or listed in exactly the status file that explains why not, and that
  an image of text and a scanned PDF get their OCR sidecars. It then runs the real setup script and ingest
  container against a throwaway single-node Elasticsearch, and checks that every extracted file
  became a document with the right status, content and `source_chain`.
- Reproduce each failure before fixing it. Kill the ingest container mid-run and confirm the
  file is retried; submit a `magnet:` URL and confirm it is rejected rather than leaked; add a
  never-completing URL and confirm the pipeline reports it as stalled rather than hanging.
- Re-run the reconciliation under "Live reconciliation" and require the numbers to agree,
  modulo known duplicates. The ingest summary now prints most of this at the end of every run.

## Already fixed

| Item | What was wrong | Commit |
|---|---|---|
| 1 | Ingest wrote the "done" marker before Elasticsearch confirmed the document, so a crash mid-upload made a file look processed forever | `8e6bbdf` |
| 2 | `len(None)` on an unreadable file, and a narrow `except`, could kill an entire ingest run | `8e6bbdf` |
| 3 | Elasticsearch, Kibana, Gotenberg and JupyterLab published on `0.0.0.0`; Jupyter ran with authentication disabled | `92297dd` |
| 4 | Logstash crash-looped on the obsolete `http.host` setting and started by default despite being unused | `92297dd` |
| 5 | Only `http-proxy`/`https-proxy` were set, so any other scheme bypassed TOR silently | `5ce18cc` |
| 6 | One unreachable URL stalled the pipeline forever, and `tellStopped` read only the first 1000 entries | `5ce18cc` |
| 7 | `.env` held the passwords but was tracked by git | `92297dd` |
| 8 | `addurl.sh` built JSON by string interpolation, so a URL containing a quote failed silently | `5ce18cc` |
| 9 | `TORSERVNUM` was set but read by nothing, so it never changed the number of TOR circuits | `5e5232c` |
| 10 | Two problems in `downloader/install-release.sh`'s v2ray installer, on top of `creatorrc.py`/`guard_country_resolver.py` already being vendored (`downloader/creatorrc/VENDORED.md`) and 7-Zip already being checksummed (`unpack/VENDORED.md`, `c80f15c`): it verified its download only against a `.dgst` checksum fetched from the very same GitHub release, no protection against a compromised/MITM'd download at all - and, worse, the function that did even that weak check, `verification_v2ray()`, was defined but never actually called from `main()`, so v2ray was being installed with zero integrity checking of any kind. Now pinned to a specific version (`v5.53.0`) with a real sha256 recorded in `downloader/VENDORED.md` for each architecture this project's builds actually target (x86_64/aarch64), verified end-to-end against the real GitHub release (downloaded independently, hashed directly, cross-checked against the published `.dgst`) and confirmed live: `docker compose build downloader` succeeds and the resulting container runs a working `v2ray 5.53.0` | `5397c4d` |
| 11 | Clearnet routing policy was accidental rather than decided | `5ce18cc` |
| 13 | The move from `downloader/data` to `files` had no collision handling, no success check, and never retried | `95fd325` |
| 14 | Extraction was two fixed passes, so archives nested three or more levels deep were found only by accident | `996f479` |
| 15 | Archive detection was a fixed extension list, so a `.rar` inside a `.zip` was never extracted | `996f479` |
| 16 | `ZIP_PASSWORD` was silently ignored on nested archives | `996f479` |
| 17 | Wrong password, corrupt, and not-an-archive were indistinguishable and all logged the same misleading message | `996f479` |
| 18 | No zip-slip/decompression-bomb/disk-space guard and no timeout on `7zz`/`readpst` | `44ff308` |
| 19 | `unpack/start.sh` extracted one archive at a time regardless of available CPU cores | `010903c` |
| 20 | Config reading in `unpack/start.sh` used substring matching instead of being section-aware | `010903c` |
| 21 (OCR only) | A scanned passport or invoice saved as a plain image indexed with no searchable text at all | `23ac2e8` |
| 21 (email beyond PST) | Only `.pst` was handled; `.msg`/`.eml`/`.mbox`/`.ost` were left as opaque blobs, and `.msg` in particular risked being shredded by 7-Zip's own OLE/CFBF "Compound" archive detection before Tika ever saw it | `2c8809f` |
| 22 | The index mapping was entirely dynamic; `sha256`/`filename` were analyzed as text and the cluster was permanently `yellow` | `c8b0f59` |
| 24 | Every ingested file was a separate `PUT /_doc`, not batched via `_bulk` | `c8b0f59` |
| 25 | Nothing reconciled files on disk against documents indexed, and the counts were never Kibana-visible | `44ff308` |
| 26 | A run marked itself complete even when files had failed | `8e6bbdf` |
| 27 | `use_sqlite=True` failed immediately in the container, and its own database's own producer used a different path | `c8b0f59` |
| 28 | `bin/pathfix.py` read whole files into memory instead of streaming | `c8b0f59` |
| 29 (partly) | The unused `attachment` ingest pipeline was created alongside the one actually used | `c8b0f59` |
| 30 | README's "only run ingest" command referenced a script that does not exist | `c8b0f59` |
| 31 | The only way to answer "does this leak contain my friend's personal data" was free-text KQL | `23ac2e8` |
| 32 (language detection only) | The notebook hand-applied both stopword lists at once instead of detecting which language a document is actually in | `23ac2e8` |
| 33 | Mail threads, template letters, and versioned files that share most of their content had no way to be grouped short of exact sha256 matches | `4d94a47` |
| 34 | No Kibana-visible signal existed for "still encrypted"/"corrupt"/"unsafe", only plain files on disk | `a6fef83` |
| 35 | Password in the connection URL, hardcoded/duplicated index name, and a full-corpus pull for the word cloud | `a6fef83` |
| 37 | No test suite and CI ran only super-linter/osv-scanner; found and fixed a `re.match` gap in `web/app.py` and two CodeQL findings (embedded-credential URLs) in `ingest.py` along the way | `931e508` |
| 38 | `ES_JAVA_OPTS` was hardcoded, forcing the 18 GB Docker requirement on everyone regardless of dump size | `3f3cf9b` |
| 39 (ingest) | `ingest.py` had no per-file log, only an end-of-run summary | `3f3cf9b` |
| 40 | `evtx2json/`, `evtx/`, `json/`, `syslog/` and `extensions/` were a half-built log-ingest path from closed issue #1, wired into nothing - and it silently created a credentialed `filebeat_internal` account with a write role on every instance | `c300891` |
| 42 | Nothing verified that traffic meant for TOR actually left via TOR; a broken proxy chain would have downloaded in the clear without saying so | `TORCHECK_COMMIT` |
| 41 | Multiple copies of a never-before-seen file could all be uploaded and Tika-parsed before any marker existed | `f228de5` |
| 43 | `web` and `ingest.py` kept two independent, unsynchronized sha256 symlink trees | `c8b0f59` |
| 44 | `creatorrc.py` failed on every start, so TOR ran on stock defaults and the guard tuning was never applied | `014be0f` |
| 46 | A document's only location info was `filename`, revealing one level of nesting by accident (the immediate parent archive's sha256 as a directory name) and nothing past that, nor the original download URL - reconstructing provenance meant manually walking `logs/unpack.log` backward. Confirmed the nesting gap doesn't just look incomplete, it genuinely doesn't compound: a nested archive B extracted from A gets a brand-new top-level `/extracted/files/<sha_B>/...` destination, not nested under A, so a grandchild of B has zero path reference to A. Fixed with a right-sized lineage log - one edge per *extracted archive*, not per file inside it (item 45 found single archives expanding into 1000+ files, so per-file would have been needlessly large) - `unpack/start.sh`'s new `record_lineage_edge()`, plus `deis/download.sh`/`deis/done.sh` capturing url→sha256 at the one point both are known (aria2 reports url+path together, but only `done.sh` computes a stable sha256, once the file has survived its own dup-rename). `ingest.py`'s `resolve_source_chain()` walks the two tables at ingest time into a `source_chain` field. Verified with 10 unit tests (including a synthetic 3-level chain, confirming it actually compounds now) plus a real 2-level nested-zip fixture pushed through the actual `dispatch_round`/`process_zip_like` wiring in the live containers end-to-end - the resulting document's `source_chain` correctly showed both hops | `d2cc369` |
| 36 | `deis search` returned a bare filename/link list, no content preview - and a scan's own findings (`pii-report`/`entity-report`, item 31/32 follow-ups) had no equivalent for arbitrary free-text search results. `cmd_search` now requests Elasticsearch's own `highlight` API against `attachment.content` (the only field it ever queries) and shows a snippet per hit - bolded in the terminal table (rich markup, with a real document's own literal `[` escaped first so it can't be misread as a style tag), plain-text in `--output <file>.csv` (the same scroll-everything CSV export shape as `pii-report`/`entity-report`, `filename`/`sha256`/`snippet`/`link`). Also added the "saved search per detected entity type" half: three new Kibana searches (persons/organizations/locations) alongside the existing combined "Documents with named entities" one. Verified live against the real corpus (5,797 real hits for a real search term, CSV row count matching the printed total exactly) plus 5 new unit tests for the snippet-formatting helpers | `a6aa37e` |
| CLI | Running DEIS meant memorizing docker compose profile incantations and checking four marker-file directories by hand | `065c714` |
| 45 | unpack's "try extracting it" detection is signature-based, not extension-based, so `.xlsx`/`.docx`/`.pptx`/ODF files (real ZIP archives internally) and legacy `.doc`/`.xls`/`.ppt` (OLE/CFBF, 7-Zip's own "Compound" format) were shredded into internal XML parts or raw property streams instead of reaching Tika whole - found via the "Top folders" dashboard panel showing OOXML-internal folder names, then confirmed against a real corpus: one `.xlsx` became 1029 meaningless documents, one `.xls` extracted to only its two metadata streams with the actual spreadsheet data stream never surviving at all | `4837d32` |
| 45 (extensionless/mis-extensioned OOXML) | item 45's fix is extension-based, so it left two gaps: Visio's own OOXML formats (`.vsdx` and friends) were simply missing from the list, and a genuine OOXML file saved under a generic name (Office temp/autosave files, e.g. `5358139.tmp`) had no way to be recognized at all, unlike `is_ole_document()`'s existing magic-byte fallback for the legacy OLE format - found live via `logs/unpack.log` from a real import run: 4 real files (2 `.tmp`, 2 `.vsdx`) shredded into 15+ loose internal XML documents each. `is_ooxml_or_odf_zip()` adds a cheap two-stage content check (ZIP signature, then python3's stdlib `zipfile` checking for a root-level `[Content_Types].xml`/`mimetype` entry) - verified against the exact real files this was found from (preserved by `dispose_of_original`) inside the actual container image, plus real `.zip` archives from the corpus confirming ordinary archives are still extracted normally | `558e0e0` |
| 21 (MS Access) | `.mdb`/`.wdb` databases indexed with `content_length: 0` - Tika has no Access parser. `maybe_export_access_tables()` exports every table to a `<name>.<table>.csv` sidecar via `mdbtools`, same pattern as OCR's `.ocr.txt` - confirmed against a real corpus (a Swedish accounting export's `.wdb` files), including one 160KB staff/payroll table that previously had zero searchable content | `264fc39` |
| 21 (password-cracking) | A single individually-encrypted document (`.docx`/`.xlsx`/`.pdf`, as opposed to an encrypted *archive*) never had `deis.cfg`'s password list tried against it. `decrypt_office_document()`/`decrypt_pdf_document()` do, via `msoffcrypto-tool`/`qpdf` respectively - confirmed against a real corpus (8 individually-encrypted files, all Office format) and a synthetic encrypted-PDF fixture; a recovered document is flagged `extraction_status: decrypted` in Kibana, distinct from a document that was never protected | `264fc39` |
| 21 (`.csv` as rows) | `.csv` files indexed as one flattened text blob, precluding a precise per-record query. `parse_csv_rows()` additionally indexes each row into its own document (a new `leakdata-rows-*` index, `row` mapped `flattened` to sidestep `total_fields.limit` across arbitrary/unbounded column names) - confirmed against the real corpus: 1,046,145 rows across 425 files, including Swedish debt-collection (`Kronofogden`) records where `row.Personnummer`/`row.Namn`/`row.Belopp` are now exact-match queryable. Two real bugs found and fixed during this verification: a `ready_rows_only` file (blob already indexed, only rows newly added) was silently uncounted in the run summary (427 files on the real corpus); and `setup/export.ndjson` is baked into the `setup` image at build time, unlike bind-mounted `entrypoint.sh` - an edit silently kept importing the stale pre-edit Kibana objects until the image was rebuilt (now commented in `setup/Dockerfile`). Confirmed live: `flattened` range queries compare lexicographically as strings, not numerically (`"906" > "1000"`) - exact-match queries are fully reliable, numeric range filtering is not, out of scope for this round. `.xlsx`/SQL dumps/SQLite remain open (see item 21 above) | `15199a7` |
| 21 (`.xlsx` as rows) | Same problem as `.csv` above, for workbooks. `parse_xlsx_rows()` parses stdlib-only (`zipfile` + `xml.etree.ElementTree`, not `openpyxl` - see supply-chain reasoning in `ingest.py`), tagging each row with `_source_table` (the sheet name) since a workbook can have several sheets, unlike a CSV. Verified directly against 2,542 real `.xlsx` files from the corpus, then confirmed through a full live Elasticsearch ingest pass once the in-progress extract run it was queued behind finished: 1,147,375 real rows landed in `leakdata-rows-000001`, including real payroll data (`Namn`/`Personnr`/`Ny lön` columns across 13-17-sheet workbooks). Found and fixed one real bug during this verification: the decompression-bomb guard's first cut (100MB absolute cap per XML part) wrongly rejected two legitimate large payroll/timesheet workbooks (107MB/151MB worksheet parts, real formatting bloat, not hostile) - replaced with a compression-ratio check mirroring item 18's own `max_compression_ratio` (200:1) plus a much more generous 1GB absolute backstop. The 8 remaining real parse failures in that sample are genuinely not `.xlsx` (an open `~$`-prefixed Excel lock file, and 7 files still password-protected - both correctly reported as errors rather than crashing) | `4182a6f` |
| 32 (entity extraction) | No structured people/organizations/locations fields existed - only free-text KQL. `bin/entities.py` runs spaCy's trained NER (`en_core_web_sm`/`sv_core_news_sm`, per-language label schemes confirmed directly rather than assumed - English splits GPE/LOC, Swedish doesn't and uses PRS not PERSON) via the new `deis entity-scan` subcommand, same scroll/bulk-update/`--rescan` shape as `pii-scan`. `entities.persons`/`organizations`/`locations`/`has_entities` mapped `keyword`/`boolean`; new Kibana saved search "Documents with named entities". `[entities] max_chars` (deis.cfg, default 20000, 0 = uncapped) bounds spaCy's cost per document - a real 194,000-character document from this corpus measured ~7.5s for tok2vec+ner alone, and excluding the rest of spaCy's pipeline (tagger/parser/lemmatizer/morphologizer, also applied) barely moved that number, so an uncapped scan of a corpus with many such documents would take hours. Verified with 196 unit tests against the real, pinned models (not mocked), then confirmed live: 4,287 real documents flagged `entities.has_entities: true` out of 17,872 indexed, with real names/organizations/locations surfacing (e.g. real employee names alongside `Gallus AB`/city names in Swedish payroll documents) - "sm"-tier NER is imperfect as expected (an occasional person misfiled as an organization or vice versa), a known, accepted limitation of this model tier, not a bug | `655609b` |
| 31 (card number false positives) | `card_numbers` only required a Luhn checksum, and Luhn alone passes ~1 in 10 random digit strings by chance - not rare enough against a corpus this dense with other 13-19 digit numeric runs (invoice numbers, accounting references, concatenated dates). Found via the new `deis pii-report` (`62b8b61` - lists what a prior `pii-scan` already found, capped table or full CSV via `--output`, since the scan's own summary only ever printed per-type counts): of 6,115 real `card_numbers` values already flagged in a live scan, 4,760 (78%) were not shaped like any real card network's issuer-prefix/length rule (ISO/IEC 7812), e.g. three concatenated dates in a real accounting document. `_card_network()` adds that second, independent check (Visa/Mastercard/Amex/Discover/Diners/JCB) on top of Luhn; only affects documents scanned after the fix - existing false positives clear on the next `pii-scan --rescan` | `aa6e7a0` |
| 47 | Every document's only structural facts were buried in its path (`nesting_depth`) or absent entirely (`file_size`, `extension`, whether its text was truncated by Tika's `indexed_chars` cap, whether its extension disagreed with its real content) - none of it a real, aggregatable field. `ingest.py`'s `prepare_file()`/`build_bulk_body()` now write `file_size`/`extension`/`nesting_depth` at ingest time, plus a per-document `indexed_chars_limit` (via the attachment processor's `indexed_chars_field`, `deis.cfg`'s `indexed_chars`/`indexed_chars_pdf` - PDFs get a much larger cap, since a scanned 300-page report is exactly the document most likely to need one) that a new stored script (`deis-classify-file`, mirroring `deis-detect-language`'s pipeline-plus-backfill shape) turns into `content_truncated`/`mime_mismatch` once Tika has run. The same round adds `sensitive_class`: a content-signature/name/extension classifier (`classify_sensitive()`) flagging key material, credential stores, config-embedded secrets, remote-access configs, executables (PE/ELF/Mach-O by magic number, not extension), databases, disk images and ransom notes - cheap even for formats this pipeline doesn't parse, since a dump containing a disk image is worth knowing about whether or not its contents are ever opened. | `pending` |
| 48 | Personal-identifier detection (item 31) covered only Sweden and only Luhn/mod-97-checksummed types, and the same person's personnummer written two ways (`800101-1234` vs `19800101-1234`) pivoted to two different values. `bin/pii.py` adds Swedish organisationsnummer/bankgiro/plusgiro, Norwegian fødselsnummer (two independent mod-11 check digits), Finnish henkilötunnus (mod-31), and Danish CPR-nummer (shape only - its checksum was abolished in 2007, and a shape-valid CPR that's also a checksum-valid Swedish personnummer is left to the latter), plus `normalize_personnummer()`/`pii.personnummer_normalized` rewriting every match to a canonical 12-digit form. | `pending` |
| 49/52 | No detector existed for the victim's own credentials or infrastructure - only personal identifiers (item 31) and free-text search. `bin/secretscan.py` adds `detect_secrets()` (private-key headers, AWS/GitHub/Slack/Google tokens, JWTs validated by decoding their own header, `user:password@host` URLs, `password = ...` assignments) and `detect_artifacts()` (IPv4/IPv6 split public/private, UNC paths, usernames from home-directory paths and `DOMAIN\user`, hostnames, `.onion` addresses, Bitcoin addresses validated by base58check/bech32m), run together by the new `deis secret-scan`/`secret-report` subcommands - same scroll/bulk-update/`--rescan` shape as `pii-scan`. | `pending` |
| 50 | An mbox mailbox indexed as one flattened blob (which message said what, from whom, was lost), an RFC 822 message's sender/recipients/subject/date existed only as unstructured text Tika happened to extract, and an attachment inside a message was never itself opened, row-indexed, or OCR'd the way one sitting loose in an archive would be. `unpack/mail.py` (stdlib `mailbox`/`email`, no new dependency) splits a mailbox into one `.eml` per message and extracts each message's attachments into sidecar directories `unpack/start.sh` queues for the next extraction round (`deis.cfg`'s `mbox_split`/`mail_attachments`, both on by default) - a forwarded message inside a message is itself written out as a nested `.eml`. `ingest.py`'s `parse_email()`/`looks_like_rfc822()` (detecting a message by its header block, not its extension, since `readpst` output has none) write the parsed `email` field. | `pending` |
| 51 | GPS coordinates were the only signal `deis geo-scan` pulled from a JPEG's Exif data - which camera/phone took it, what software last wrote the file, and when the shutter actually fired (as opposed to the file's own filesystem `timestamp`, whenever it was last copied) were left on the table despite being in the same Exif IFD already being walked. `bin/geo.py`'s `extract_exif()` shares `extract_gps()`'s own JPEG/Exif-segment walker (`_find_exif()`, factored out of both) to add `exif.make`/`model`/`software`/`datetime_original`, written by `geo-scan` alongside `location`. | `pending` |
| 53 | A row parsed from a `.csv`/`.xlsx` (item 21) had no way to ask "which files have a column like this" short of scanning every row - `row` is a `flattened` field, whose keys aren't aggregatable on their own. `parse_csv_rows()`/`parse_xlsx_rows()` now return each file's own column names in their metadata; `ingest.py` writes them onto every row document (`columns`) and, once a file's rows are confirmed indexed, back onto the file's own document too (`row_count`/`row_columns`/`rows_truncated`, via a new `build_row_metadata_body()`/`row_metadata_request()` pass after the rows themselves land) - real fields Kibana's "Corpus triage" dashboard aggregates directly. | `pending` |
| 54 | The corpus check item 21 itself prescribes before building any new extractor ("check for real instances of each format first") had no tooling of its own - just a `find`/`grep` recipe to run by hand. `deis inventory` runs the equivalent as one Elasticsearch aggregation: per-extension document count, total bytes, no-text rate (the formats where a new extractor would actually pay off), truncation rate, and what Tika thinks the content really is, plus `sensitive_class`/`mime_mismatch` totals. | `pending` |
| 55 | The one Kibana dashboard (`Leaked data`) covered MIME distribution and extraction status only - nothing surfaced the new PII/entity/secret/email/EXIF/structural fields above without hand-building Lens visualizations in the UI, undocumented and unreviewable as code. `setup/dashboards.py` generates seven new dashboards (Subject lookup, Personal data, Entities, Email, Secrets and sensitive files, Corpus triage, Timeline, Ingest health) plus their saved searches as Python data structures with stable, title-derived ids, writing them into `setup/export.ndjson` alongside the original hand-exported objects (left untouched) - `just dashboards` regenerates after an edit, and `just test`/CI fail if the checked-in file drifts from what the generator would produce (`tests/test_dashboards.py` also checks every panel's field references resolve against the real index mapping). | `pending` |
| 56/57 | "Is this person in the dump" had no single command - `pii-report`/`entity-report`/`search` each covered one angle, and a victim organization's own employee list had no way to be checked in bulk. `deis subject <value>` (`classify_identifier()`/`subject_queries()`) detects whether a term is a personnummer, an email, or a name/phrase and checks every place that kind of value can appear - identifiers, content phrase, entities, usernames, mail headers, and an exact spreadsheet-cell match - reporting which matched per document. `deis watchlist <file>` runs the same lookup for every line of a supplied list, with `--tag` recording each hit onto its document's new `watchlist_hits` field. | `pending` |
| 58 | `deis search` had no tolerance for a misspelled name and no way to search the structured `leakdata-rows-*` index from the terminal at all - only Kibana's `row.<Column>: "<value>"` syntax reached it. `--fuzzy` adds Elasticsearch's own edit-distance matching to the existing content search; `--rows` (`cmd_search_rows()`) runs an exact term query against the rows index instead, showing the whole matched row. | `pending` |
| 59 | Handing a result to someone outside the pipeline (the affected person, legal) meant either giving them Kibana access to an index as sensitive as the dump itself, or manually compiling numbers. `deis report --html <file>` (`build_html_report()`) writes a self-contained, escaped-throughout HTML page of counts and top values only - funnel, unprocessable files, PII/entity/secret/email/watchlist summaries - never document content or found identifier values. | `pending` |

A review of items 21/31/32/33 and the CLI afterwards found four defects in the work above,
fixed in `f2702b5` and `f35014c`: `simhash.fingerprint()` returned 0 rather than "no result"
for text with no alphabetic words, so every numeric/tabular document was a distance-0 match
for every other one and they collapsed into one bogus cluster; `es_bulk()` ignored its
response, and `_bulk` answers 200 OK even when every item in it failed, so `pii-scan` and
`dedupe-scan` could write nothing while printing a full results table; `deis init` left
`.env` world-readable; and the notebook's results table interpolated leak-dump filenames
into an HTML widget unescaped. Item 33's clustering counts were re-measured after the
fingerprint fix; documents with no alphabetic words are now reported as skipped instead
of being grouped together, which is where most of the earlier inflation came from.

Item 11 was resolved as a deliberate decision, worth recording: **`.onion` goes through TOR
because nothing else resolves it, and everything else is fetched directly**, because the
operator is expected to be on a VPN and routing clearnet traffic through TOR only makes it
slower. `FORCE_TOR=true` restores the everything-through-TOR behaviour. The preflight TOR
leak test suggested in the original item 11 was not implemented and is still worth having;
see item 42 above.

## Deliberately not doing

| Item | Why not |
|---|---|
| 12 | Integrity verification against a published checksum. Leak sites essentially never publish hashes for their dumps, so it would sit unused. `ingest.py` already computes a real sha256 from the file as ingested, which catches corruption indirectly. |
| 23 | ILM/rollover for `leakdata-*`. Solves an index growing unbounded across many cases sharing one long-lived cluster - not this project's model, which is one DEIS instance per leak, with the Elasticsearch volume wiped and the stack recreated for each new one. Item 22's mapping fix already takes effect from scratch on every freshly recreated instance without it; rollover would only add alias-management complexity (touching `ingest.py`, the notebook, and the dashboards) for a scenario that doesn't occur here. |
