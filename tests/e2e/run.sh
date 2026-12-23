#!/bin/bash
# Runs the unpack container end to end against freshly generated hostile
# fixtures, ingests what came out into a throwaway single-node Elasticsearch
# with the real ingest container, then checks the outcome with pytest. Used by CI (tests.yml) and
# `just test-e2e`; needs a running Docker daemon.
#
# Usage: tests/e2e/run.sh [WORKDIR]   (default: a new temporary directory)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKDIR="${1:-$(mktemp -d)}"
IMAGE="deis-unpack-e2e"
INGEST_IMAGE="deis-ingest-e2e"
ES_IMAGE="deis-elasticsearch-e2e"
SETUP_IMAGE="deis-setup-e2e"
# Unique per run; also the name of the network the containers share.
RUN="deis-e2e-$$"

cleanup() {
    docker rm --force --volumes "${RUN}-es" "${RUN}-setup" > /dev/null 2>&1 || true
    docker network rm "${RUN}" > /dev/null 2>&1 || true
}
trap cleanup EXIT

mkdir -p "${WORKDIR}"/{files,extracted,status,logs,passwords,db}
cp "${REPO_ROOT}/deis.cfg.default" "${WORKDIR}/deis.cfg"

# A throwaway password, fresh per run: written to the password list unpack
# reads (the container's /passwords), and handed to the fixture generator,
# which encrypts known-password.zip with it.
KNOWN_PASSWORD="$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')"
printf '# unpack e2e test\n%s\n' "${KNOWN_PASSWORD}" > "${WORKDIR}/passwords/e2e.txt"

ELASTIC_PASSWORD="$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')"
export ELASTIC_PASSWORD

docker build --quiet --tag "${IMAGE}" "${REPO_ROOT}/unpack" > /dev/null
docker build --quiet --tag "${INGEST_IMAGE}" "${REPO_ROOT}/ingest" > /dev/null
docker build --quiet --tag "${ES_IMAGE}" "${REPO_ROOT}/elasticsearch" > /dev/null
docker build --quiet --tag "${SETUP_IMAGE}" "${REPO_ROOT}/setup" > /dev/null

# Started first, so it boots while unpack works. No published port: nothing
# but the containers on this network needs to reach it.
docker network create "${RUN}" > /dev/null
docker run --detach --name "${RUN}-es" \
    --network "${RUN}" --network-alias elasticsearch \
    --volume "${REPO_ROOT}/elasticsearch/config/elasticsearch.yml:/usr/share/elasticsearch/config/elasticsearch.yml:ro" \
    --env ELASTIC_PASSWORD --env discovery.type=single-node \
    --env ES_JAVA_OPTS="-Xms1g -Xmx1g" \
    "${ES_IMAGE}" > /dev/null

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

# curl inside the Elasticsearch container, as the elastic user.
es() {
    local path="$1"
    shift
    # shellcheck disable=SC2016 # expanded by the container's shell
    docker exec "${RUN}-es" sh -c \
        'path="$1"; shift; curl --silent --fail --user "elastic:${ELASTIC_PASSWORD}" "$@" "http://localhost:9200/${path}"' \
        sh "${path}" "$@"
}

# The real setup script creates the pipeline and index templates ingest
# depends on. It then waits for Kibana, which doesn't exist here, so stop it
# once the last Elasticsearch object it creates is in place.
docker run --detach --name "${RUN}-setup" --network "${RUN}" \
    --volume "${REPO_ROOT}/setup/entrypoint.sh:/entrypoint.sh:ro" \
    --volume "${REPO_ROOT}/setup/lib.sh:/lib.sh:ro" \
    --env ELASTIC_PASSWORD \
    "${SETUP_IMAGE}" > /dev/null
waited=0
until es _index_template/deis-ingest-runs > /dev/null 2>&1; do
    if [[ "${waited}" -ge 300 ]]; then
        echo "Elasticsearch was not set up within ${waited} seconds; container output:" >&2
        docker logs --tail 50 "${RUN}-es" >&2
        docker logs --tail 50 "${RUN}-setup" >&2
        exit 1
    fi
    sleep 2
    waited=$((waited + 2))
done
docker rm --force "${RUN}-setup" > /dev/null

# extract_done exists by now, so this ingests once and exits.
timeout 600 docker run --rm --network "${RUN}" \
    --volume "${WORKDIR}/extracted:/extracted" \
    --volume "${WORKDIR}/status:/status" \
    --volume "${WORKDIR}/deis.cfg:/deis.cfg" \
    --volume "${WORKDIR}/db:/db" \
    --volume "${WORKDIR}/logs:/logs" \
    --env ELASTIC_PASSWORD \
    "${INGEST_IMAGE}" > "${WORKDIR}/ingest.log" 2>&1 || {
    echo "ingest container failed; its output:" >&2
    cat "${WORKDIR}/ingest.log" >&2
    exit 1
}

# Everything the tests need from Elasticsearch, so they only read files.
es "leakdata-*/_refresh" --request POST > /dev/null
es "leakdata-index-*/_search?size=1000" > "${WORKDIR}/documents.json"

cd "${REPO_ROOT}"
DEIS_E2E_DIR="${WORKDIR}" uv run pytest -q tests/e2e
