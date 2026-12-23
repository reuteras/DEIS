#checkov:skip=CKV_DOCKER_2
#checkov:skip=CKV_DOCKER_3
FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc

RUN mkdir -p /deis/bin

COPY *.sh /deis/bin/
COPY crawl_links.py /deis/bin/
COPY crontab.txt /deis/

# hadolint ignore=DL3018
RUN apk upgrade --no-cache && \
    apk add --no-cache \
        bash \
        curl \
        jq \
        python3

ENV OWNER_UID=1000
ENV OWNER_GID=1000

# busybox's crond (part of the base image) runs every job in
# /etc/crontabs/deis as the deis user. The crontab stays root-owned - busybox
# only loads root-owned crontabs, and the jobs can't rewrite their own
# schedule - and Alpine's default root crontab is removed, so nothing cron
# starts runs as root. crond itself must stay root to switch users, hence no
# USER line; see dcron.sh.
RUN addgroup -g 1000 -S deis && adduser -u 1000 -S deis -G deis && \
    install -o root -g root -m 0644 /deis/crontab.txt /etc/crontabs/deis && \
    rm -f /etc/crontabs/root

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["/bin/sh", "-c", "pgrep crond || exit 1"]

CMD ["/deis/bin/dcron.sh"]
