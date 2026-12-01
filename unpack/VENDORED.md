# Pinned dependencies

## 7-Zip

`install.sh` downloads the 7-Zip console build fresh from 7-zip.org at image build time (it
is a real binary, not something practical to vendor into git), but pins the version and
checks the download against a hash recorded here, rather than trusting whatever the
download returns.

- Source: <https://www.7-zip.org/download.html> (files from its linked
  <https://github.com/ip7z/7zip/releases>)
- Version: 26.06
- Pinned on: 2026-12-01
- sha256:
  - `7z2606-linux-x64.tar.xz`: `2b539cf067b2ad48e1baa5093dbaa8818b73542d1222a0ffde9dc5f2922ea62e`
  - `7z2606-linux-arm64.tar.xz`: `edcc408aacce77da5223728f2eceb5e9f6dc713b8a9df934ad21e2a7f7560627`

To upgrade: read the 7-Zip changelog, download both architectures' tarballs from
`https://github.com/ip7z/7zip/releases/download/<NN.NN>/7z<NNNN>-linux-<arch>.tar.xz`
(7-zip.org's download page links there; the old `https://www.7-zip.org/a/` path has no
files after 26.03, and GitHub's 26.03 files hash identically to the ones pinned from it), record their sha256 here and in
`VERSION`/`SHA256` in `install.sh`, and verify the change is reviewed rather than automated -
7-Zip does not publish independent per-file checksums, so this hash is only as
trustworthy as the download that produced it.

## msoffcrypto-tool

Password-cracking for individually-encrypted Office documents (as opposed to encrypted
*archives*, which 7-Zip already handles) - see `deis.cfg.default`'s
`document_decrypt_office` key. Installed via `pip` into its own venv
(`/opt/msoffcrypto-venv`) at image build time, since Debian trixie has no package for it and
enforces PEP 668 (no unmanaged system-wide `pip install`); `python3-venv` itself is
build-time only and autoremoved afterwards, same as `wget`/`xz-utils`.

- Source: <https://pypi.org/project/msoffcrypto-tool/>
- Version: 6.1.0 (requires Python >= 3.11; dependencies unchanged)
- Pinned on: 2026-12-01

To upgrade: read the changelog on <https://github.com/nolze/msoffcrypto-tool/releases>,
check what its own dependencies (`cryptography`, `olefile`) pull in at the new version, and
bump the pinned version in `Dockerfile`'s `pip install` line.
