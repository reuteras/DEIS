#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
#checkov:skip=CKV_DOCKER_7
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

LABEL maintainer="sn0b4ll"

WORKDIR /home

COPY *.patch ./
COPY --chmod=777 install-release.sh ./

# hadolint ignore=DL3018
RUN apk upgrade --no-cache && \
    apk add --update --no-cache bash tor tzdata vim autoconf build-base git libgcc gmp libtool gnutls gnutls-dev nettle libssh2 libssh2-dev ca-certificates c-ares c-ares-dev libxml2 libxml2-dev sqlite-libs sqlite-dev automake cppunit cppunit-dev util-macros gettext gettext-dev zlib zlib-dev curl unzip && \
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
    make install && \
    apk del autoconf build-base git libtool gnutls-dev libssh2-dev c-ares-dev libxml2-dev sqlite-dev automake cppunit-dev util-macros gettext-dev zlib-dev curl unzip

WORKDIR /home
# hadolint ignore=DL3018
RUN rm -f ./500retry.patch ./slowretry.patch ./removeconnlimit.patch ./connclosed.patch ./install-release.sh && \
    rm -rf ./aria2 && \
    apk add --update --no-cache python3 py3-stem

# Vendored rather than fetched at build time - see creatorrc/VENDORED.md.
WORKDIR /home/creatorrc
COPY creatorrc/creatorrc.py creatorrc/guard_country_resolver.py ./

RUN addgroup -g 1000 -S aria2 && adduser -u 1000 -S aria2 -G aria2

USER 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["/bin/sh", "-c", "aria2c --version || exit 1"]

CMD ["/run/run_aria2.sh"]

