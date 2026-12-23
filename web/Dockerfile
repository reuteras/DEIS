#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

WORKDIR /app

COPY *.py /app
COPY *.sh /app
COPY requirements.txt /app

# hadolint ignore=DL3008
RUN apt-get update && \
    apt-get upgrade -yq && \
    apt-get -y install --no-install-recommends \
        file \
        libmagic1 && \
    pip install --no-cache-dir -r /app/requirements.txt && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* /usr/share/doc && \
    rm -rf /usr/local/share/man /var/cache/debconf/*-old && \
    useradd -m -u 1000 -s /bin/bash web && \
    mkdir -p /extracted/sha256 && \
    chown web:web /extracted/sha256

USER 1000

EXPOSE 8081

ENV UVICORN_LOG_LEVEL=info

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8081/openapi.json', timeout=5)"]

CMD ["./startup.sh"]
