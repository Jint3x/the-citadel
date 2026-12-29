#!/bin/sh
# Prepares a clone: the pinned uv, the Git hooks and the locked environment.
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
