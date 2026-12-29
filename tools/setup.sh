#!/bin/sh
# Prepares a clone: the pinned uv, the Git hooks, the locked environment and the database
# for the tests.
# Safe to run again; the Git hooks run it before every check.
set -eu
cd "$(dirname "$0")/.."

pinned=$(sed -n 's/^required-version = "==\(.*\)"$/\1/p' pyproject.toml)
[ -n "$pinned" ] || { echo "setup: pyproject.toml pins no uv version" >&2; exit 1; }

command -v uv >/dev/null || { echo "setup: install uv first, any version" >&2; exit 1; }
# Outside the project, because any other uv version refuses to run inside it.
uv_version() { (cd / && uv --version | cut -d ' ' -f 2); }
if [ "$(uv_version)" != "$pinned" ]; then
    (cd / && uv tool install --quiet --force --exclude-newer "3 days" "uv==$pinned")
    hash -r
    [ "$(uv_version)" = "$pinned" ] || {
        echo "setup: $(command -v uv) hides uv $pinned in $(uv tool dir --bin); change PATH" >&2
        exit 1
    }
fi

git config core.hooksPath .githooks
uv sync --quiet --locked

# Cloud containers bring Docker, but it isn't running there.
if ! docker info >/dev/null 2>&1; then
    if [ "$(id -u)" != 0 ] || ! command -v dockerd >/dev/null; then
        echo "setup: start Docker first; the tests need it for their database" >&2
        exit 1
    fi
    log=$(mktemp -t dockerd.XXXXXX)
    # On its own, so that it outlives this script and the Git hook that called it.
    setsid dockerd </dev/null >"$log" 2>&1 &
    tries=0
    until docker info >/dev/null 2>&1; do
        tries=$((tries + 1))
        [ "$tries" -le 60 ] || { echo "setup: Docker doesn't start, see $log" >&2; exit 1; }
        sleep 0.5
    done
fi
database() { docker compose --progress quiet up --detach --wait; }
# Another clone may be starting it at the same moment. Then the second attempt finds it.
database 2>/dev/null || { sleep 1; database; }
