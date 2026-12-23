#!/bin/sh
# Container entrypoint (runs as root). Starts busybox crond, which runs every
# job in /etc/crontabs/deis as the unprivileged deis user (uid 1000) - so the
# scripts that talk to leak sites, aria2 and TOR never run as root. crond
# itself has to stay root: busybox crond cannot switch to the job's user
# otherwise ("can't set groups: Operation not permitted").
#
# Also owns shutdown, which done.sh (now running as deis) can no longer do by
# killing the root crond itself: once done.sh marks the pipeline finished with
# /status/dies_done, wait for that done.sh run to end, then stop crond and
# exit, so the container stops as it did before.
set -eu

/usr/sbin/crond -f -l 2 -L /dev/stdout &
crond_pid=$!

stop() {
    kill "${crond_pid}" 2>/dev/null || true
    wait "${crond_pid}" 2>/dev/null || true
    exit 0
}
trap stop TERM INT

while kill -0 "${crond_pid}" 2>/dev/null; do
    if [ -f /status/dies_done ]; then
        waited=0
        while pgrep -u deis -f /deis/bin/done.sh > /dev/null && [ "${waited}" -lt 120 ]; do
            sleep 2
            waited=$((waited + 2))
        done
        echo "Pipeline finished (/status/dies_done), stopping crond."
        stop
    fi
    # Backgrounded so the TERM trap runs right away, not after the sleep.
    sleep 5 &
    wait $! || true
done

echo "crond exited unexpectedly." >&2
exit 1
