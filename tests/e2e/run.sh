#!/bin/bash
# Runs the unpack container end to end against freshly generated hostile
# fixtures, then checks the outcome with pytest. Used by CI (tests.yml) and
# `just test-e2e`; needs a running Docker daemon.
#
# Usage: tests/e2e/run.sh [WORKDIR]   (default: a new temporary directory)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKDIR="${1:-$(mktemp -d)}"
IMAGE="deis-unpack-e2e"

mkdir -p "${WORKDIR}"/{files,extracted,status,logs,passwords}
cp "${REPO_ROOT}/deis.cfg.default" "${WORKDIR}/deis.cfg"

# A throwaway password, fresh per run: written to the password list unpack
# reads (the container's /passwords), and handed to the fixture generator,
# which encrypts known-password.zip with it.
KNOWN_PASSWORD="$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')"
printf '# unpack e2e test\n%s\n' "${KNOWN_PASSWORD}" > "${WORKDIR}/passwords/e2e.txt"

docker build --quiet --tag "${IMAGE}" "${REPO_ROOT}/unpack" > /dev/null

# Built inside the image so the password-protected archives come from the
# same 7-Zip that will extract them.
docker run --rm --user "$(id -u):$(id -g)" \
    --volume "${REPO_ROOT}/tests/e2e:/e2e:ro" \
    --volume "${WORKDIR}:/out" \
    --env E2E_KNOWN_PASSWORD="${KNOWN_PASSWORD}" \
    --entrypoint python3 "${IMAGE}" -I /e2e/make_fixtures.py /out /7zz

# The container runs as uid 1000, which need not be the caller's uid.
chmod -R a+rwX "${WORKDIR}"

# start.sh waits for this marker, runs one extraction pass, then exits.
touch "${WORKDIR}/status/unpack"
timeout 900 docker run --rm \
    --volume "${WORKDIR}/files:/files" \
    --volume "${WORKDIR}/extracted:/extracted" \
    --volume "${WORKDIR}/status:/status" \
    --volume "${WORKDIR}/logs:/logs" \
    --volume "${WORKDIR}/passwords:/passwords:ro" \
    --volume "${WORKDIR}/deis.cfg:/deis.cfg" \
    "${IMAGE}" > "${WORKDIR}/container.log" 2>&1 || {
    echo "unpack container failed; its output:" >&2
    cat "${WORKDIR}/container.log" >&2
    exit 1
}

cd "${REPO_ROOT}"
DEIS_E2E_DIR="${WORKDIR}" uv run pytest -q tests/e2e
