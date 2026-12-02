#!/bin/sh
set -eu
umask 077

diretorio="${BACKUP_DIR:-/backups}"
mkdir -p "$diretorio"

salvar_backup() {
    arquivo="$diretorio/cgp-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
    parcial=$(mktemp "$diretorio/.cgp-XXXXXXXX")
    trap 'rm -f "$parcial"' EXIT
    if pg_dump --no-password --format=custom --file="$parcial" &&
        pg_restore --list "$parcial" >/dev/null &&
        mv "$parcial" "$arquivo"; then
        trap - EXIT
        echo "$(date -u +%FT%TZ) backup concluído: $arquivo"
        return 0
    fi
    rm -f "$parcial"
    trap - EXIT
    echo "$(date -u +%FT%TZ) falha no backup" >&2
    return 1
}

if [ "${1:-}" = "--agora" ]; then
    salvar_backup
    exit
fi

while :; do
    ultimo=
    for arquivo in "$diretorio"/cgp-*.dump; do
        if [ -f "$arquivo" ]; then ultimo="$arquivo"; fi
    done
    espera=0
    if [ -n "$ultimo" ]; then
        espera=$(( $(stat -c %Y "$ultimo") + 86400 - $(date +%s) ))
    fi
    if [ "$espera" -gt 0 ]; then
        sleep "$espera"
    elif ! salvar_backup; then
        sleep 60
    fi
done
