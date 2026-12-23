#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
#checkov:skip=CKV_DOCKER_7
#checkov:skip=CKV_DOCKER_8
# hadolint ignore=DL3007
FROM alpine:3.25.1@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e

LABEL maintainer="sn0b4ll"

# hadolint ignore=DL3018
RUN addgroup -g 1000 -S nginx && adduser -u 1000 -S nginx -G nginx && \
    apk upgrade --no-cache && \
    apk add --update --no-cache bash nginx

# RUN wget https://github.com/mayswind/AriaNg-DailyBuild/archive/master.zip

COPY --chmod=755 docker-entrypoint.sh /docker-entrypoint.sh

USER 1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["/bin/sh", "-c", "wget -q -O /dev/null http://127.0.0.1:8080 || exit 1"]

CMD ["/docker-entrypoint.sh"]

