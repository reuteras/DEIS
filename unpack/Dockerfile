#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
FROM debian:trixie-20261123-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

LABEL maintainer="code@ongoing.today"

COPY install.sh /
COPY start.sh /
COPY mail.py /

ENV DEBIAN_FRONTEND noninteractive

# hadolint ignore=DL3008
RUN apt-get update && \
    apt-get upgrade -yq && \
    apt-get -y install --no-install-recommends \
        ca-certificates \
        file \
        mdbtools \
        poppler-utils \
        pst-utils \
        python3 \
        python3-venv \
        qpdf \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-swe \
        wget \
        xz-utils && \
    /install.sh && \
    python3 -m venv /opt/msoffcrypto-venv && \
    /opt/msoffcrypto-venv/bin/pip install --no-cache-dir "msoffcrypto-tool==6.1.0" && \
    /opt/msoffcrypto-venv/bin/pip uninstall -y pip && \
    apt-get autoremove -y \
        ca-certificates \
        python3-venv \
        wget \
        xz-utils && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* /usr/share/doc && \
    rm -rf /usr/local/share/man /var/cache/debconf/*-old /*.txt /install.sh && \
    useradd -m -u 1000 -s /bin/bash unpack

USER 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["/bin/sh", "-c", "test -f /start.sh || exit 1"]

CMD ["/start.sh"]
