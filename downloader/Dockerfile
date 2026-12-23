#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
#checkov:skip=CKV_DOCKER_7
# Build stage: patched aria2 from source, and v2ray. Only the two binaries and
# v2ray's geo files reach the runtime image.
FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc AS build

WORKDIR /home

COPY *.patch ./
COPY --chmod=777 install-release.sh ./

# hadolint ignore=DL3018
RUN apk upgrade --no-cache && \
    apk add --no-cache autoconf automake bash build-base c-ares-dev ca-certificates cppunit-dev curl gettext-dev git gnutls-dev libssh2-dev libtool libxml2-dev sqlite-dev unzip util-macros zlib-dev && \
    ./install-release.sh && \
    git clone https://github.com/aria2/aria2.git

WORKDIR /home/aria2
RUN patch ./src/HttpSkipResponseCommand.cc < ../500retry.patch && \
    patch ./src/DownloadCommand.cc < ../slowretry.patch && \
    patch ./src/OptionHandlerFactory.cc < ../removeconnlimit.patch && \
    patch ./src/SocketBuffer.cc < ../connclosed.patch && \
    autoreconf -i && \
    ./configure && \
    make -j"$(nproc)" && \
    make install

# Runtime: aria2c's shared libraries, plus tor and Python for the start script.
FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc

LABEL maintainer="sn0b4ll"

# hadolint ignore=DL3018
RUN apk upgrade --no-cache && \
    apk add --no-cache c-ares ca-certificates gmp gnutls libgcc libintl libssh2 libstdc++ libxml2 nettle py3-stem python3 sqlite-libs tor tzdata zlib

COPY --from=build /usr/local/bin/aria2c /usr/local/bin/v2ray /usr/local/bin/
COPY --from=build /usr/local/lib/v2ray/ /usr/local/lib/v2ray/

# Vendored rather than fetched at build time - see creatorrc/VENDORED.md.
WORKDIR /home/creatorrc
COPY creatorrc/creatorrc.py creatorrc/guard_country_resolver.py ./

RUN addgroup -g 1000 -S aria2 && adduser -u 1000 -S aria2 -G aria2

USER 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["/bin/sh", "-c", "aria2c --version || exit 1"]

CMD ["/run/run_aria2.sh"]
