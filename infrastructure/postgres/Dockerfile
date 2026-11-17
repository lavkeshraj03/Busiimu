FROM postgres:18.7-bookworm
# Source the bootstrap script; do not execute code from a host bind mount.
COPY --chmod=0644 01-runtime-role.sh /docker-entrypoint-initdb.d/01-runtime-role.sh
