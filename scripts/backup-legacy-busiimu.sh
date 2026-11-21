#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

umask 077
backup_dir=.busiimu-backups
mkdir -p "$backup_dir"
backup=$backup_dir/legacy-busiimu-$(date -u +%Y%m%dT%H%M%SZ).dump
temporary=$(mktemp "$backup_dir/.legacy-busiimu.XXXXXX")
trap 'rm -f "$temporary"' EXIT
trap 'exit 1' HUP INT TERM

legacy_compose() {
    docker compose --env-file .env -f compose.legacy.yaml "$@"
}

container=$(legacy_compose ps --all --quiet postgres)
if [ -z "$container" ]; then
    echo "The legacy Compose PostgreSQL container is missing. Restore access to its volume before retiring it." >&2
    exit 1
fi
if [ "$(docker inspect --format '{{.State.Running}}' "$container")" != true ]; then
    echo "Start the existing legacy PostgreSQL container before taking its backup." >&2
    exit 1
fi

legacy_compose exec -T postgres sh -ec 'exec pg_dump -Fc -w -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$temporary"
legacy_compose exec -T postgres pg_restore --list < "$temporary" > /dev/null
mv "$temporary" "$backup"
printf 'Verified legacy PostgreSQL archive listing at %s\n' "$backup"
