#!/bin/bash

set -euo pipefail

VERSION="2606"

if [[ "$(uname -m)" == "aarch64" ]]; then
    DOWNLOAD_ARCH="arm64"
    SHA256="edcc408aacce77da5223728f2eceb5e9f6dc713b8a9df934ad21e2a7f7560627"
else
    DOWNLOAD_ARCH="x64"
    SHA256="2b539cf067b2ad48e1baa5093dbaa8818b73542d1222a0ffde9dc5f2922ea62e"
fi

archive="7z${VERSION}-linux-${DOWNLOAD_ARCH}.tar.xz"

cd / || exit
# 7-zip.org's download page links here (Igor Pavlov's own ip7z/7zip releases);
# the old https://www.7-zip.org/a/ path has no files after 26.03. Tags are
# "26.06" for VERSION "2606".
wget "https://github.com/ip7z/7zip/releases/download/${VERSION:0:2}.${VERSION:2}/${archive}"

# 7-Zip does not publish per-file checksums, so this pins against the
# hash of the file as downloaded when this version was pinned here. Bumping
# VERSION means updating these hashes in the same change - see
# unpack/VENDORED.md for how.
echo "${SHA256}  ${archive}" | sha256sum -c -

unxz "${archive}"
tar xvf "7z${VERSION}-linux-${DOWNLOAD_ARCH}.tar"
rm -rf MANUAL "7z${VERSION}-linux-${DOWNLOAD_ARCH}.tar" /7zzs
