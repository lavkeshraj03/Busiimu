#!/bin/sh
# Install only in this repository, preserving any existing custom hooks.
set -eu
busiimu_root=$(git rev-parse --show-toplevel)
busiimu_existing=$(git config --get core.hooksPath || true)
case "$busiimu_existing" in
    .githooks|"$busiimu_root/.githooks") ;;
    "")
        busiimu_hooks=$(git rev-parse --git-path hooks)
        for busiimu_hook in "$busiimu_hooks"/*; do
            case "$busiimu_hook" in *.sample) continue ;; esac
            if [ -f "$busiimu_hook" ] && [ -x "$busiimu_hook" ]; then
                echo "Existing custom Git hooks found; integrate the guard without replacing them." >&2
                exit 1
            fi
        done
        ;;
    *) echo "Existing custom core.hooksPath found; it was not changed." >&2; exit 1 ;;
esac
if [ ! -x "$busiimu_root/.githooks/pre-push" ]; then
    echo "The tracked pre-push guard must be executable." >&2
    exit 1
fi
git config --local core.hooksPath .githooks
echo "Installed the local main-push guard. GitHub web/API merges still require manual review and passing CI."
