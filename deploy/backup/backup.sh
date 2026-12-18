#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C TZ=UTC
umask 077
shopt -s nullglob

readonly backup_dir=/backups
readonly backup_name='^adify-[0-9]{8}T[0-9]{6}Z-[[:alnum:]]{8}$'
pending=

log() {
    printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >&2
}

fail() {
    log "ERROR $*"
    return 1
}

cleanup() {
    if [[ -n $pending ]]; then rm -rf -- "$pending"; fi
}

with_lock() {
    (
        trap cleanup EXIT
        flock -x 9 || { fail 'Could not lock the backup volume'; exit 1; }
        "$@"
    ) 9>"$backup_dir/.lock"
}

archive_readable() {
    pg_restore --exit-on-error --file=/dev/null "$1" >/dev/null 2>&1
}

checksum_matches() {
    local dir=$1 stored digest
    [[ -d $dir && ! -L $dir && -f $dir/sha256 && ! -L $dir/sha256 &&
       -f $dir/database.dump && ! -L $dir/database.dump ]] || return 1
    stored=$(<"$dir/sha256")
    [[ $stored =~ ^[a-f0-9]{64}$ ]] || return 1
    digest=$(sha256sum -- "$dir/database.dump") || return 1
    [[ ${digest%% *} == "$stored" ]]
}

backup() {
    local digest name
    # The lock guarantees these directories belong to interrupted runs.
    local stale
    for stale in "$backup_dir"/.incoming.????????; do
        rm -rf -- "$stale" || { fail 'Could not remove an incomplete backup'; return 1; }
    done
    pending=$(mktemp -d "$backup_dir/.incoming.XXXXXXXX") ||
        { fail 'Could not create a private staging directory'; return 1; }
    # PostgreSQL diagnostics can include SQL or row values. Log the failing phase instead.
    if ! pg_dump --no-password --format=custom --file="$pending/database.dump" >/dev/null 2>&1; then
        fail 'pg_dump failed; no backup was published'
        return 1
    fi
    if ! archive_readable "$pending/database.dump"; then
        fail 'Archive failed full read validation; no backup was published'
        return 1
    fi
    digest=$(sha256sum -- "$pending/database.dump") ||
        { fail 'Could not checksum the archive'; return 1; }
    printf '%s\n' "${digest%% *}" > "$pending/sha256" ||
        { fail 'Could not save the archive checksum'; return 1; }
    sync -d "$pending/database.dump" "$pending/sha256" ||
        { fail 'Could not flush the archive and checksum'; return 1; }
    name="adify-$(date -u +%Y%m%dT%H%M%SZ)-${pending##*.}"
    mv -T -- "$pending" "$backup_dir/$name" ||
        { fail 'Could not publish the validated backup'; return 1; }
    pending=
    log "Backup succeeded: $name"
    printf '%s\n' "$name"
}

prune() {
    local dir name expired
    expired=$(find "$backup_dir" -mindepth 1 -maxdepth 1 -type d ! -newermt '7 days ago') ||
        { fail 'Could not check backup retention'; return 1; }
    while IFS= read -r dir; do
        name=${dir##*/}
        [[ $name =~ $backup_name ]] || continue
        rm -rf -- "$dir" || { fail "Could not expire $name"; return 1; }
        log "Expired backup: $name"
    done <<< "$expired"
}

list_backups() {
    local dir
    for dir in "$backup_dir"/adify-*; do
        [[ ${dir##*/} =~ $backup_name ]] || continue
        if checksum_matches "$dir"; then
            printf '%s\n' "${dir##*/}"
        else
            log "ERROR Skipping invalid backup: ${dir##*/}"
        fi
    done
}

daily_backup() {
    local dir
    prune || return 1
    for dir in "$backup_dir"/adify-"$1"T*; do
        if [[ ${dir##*/} =~ $backup_name ]] && checksum_matches "$dir"; then
            return 0
        fi
    done
    backup >/dev/null
}

schedule() {
    local at=${ADIFY_BACKUP_TIME_UTC:-03:00} date_today time_now completed=
    [[ $at =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] ||
        { fail 'ADIFY_BACKUP_TIME_UTC must use HH:MM (UTC)'; return 1; }
    log "Daily backup scheduled for $at UTC; retention: 7 days"
    while true; do
        read -r date_today time_now < <(date -u '+%Y%m%d %H:%M')
        if [[ $completed != "$date_today" && ! $time_now < "$at" ]]; then
            if with_lock daily_backup "$date_today"; then completed=$date_today; fi
        else
            with_lock prune || true
        fi
        sleep 60
    done
}

restore() {
    local name=$1 target=$2 dir
    [[ $name =~ $backup_name ]] || { fail 'Expected a published backup ID'; return 1; }
    [[ $target =~ ^[a-z][a-z0-9_]{0,62}$ && $target != "$PGDATABASE" ]] ||
        { fail 'Provide a different, fresh target database name'; return 1; }
    dir="$backup_dir/$name"
    if ! checksum_matches "$dir" || ! archive_readable "$dir/database.dump"; then
        fail "Backup is incomplete or corrupt: $name"
        return 1
    fi
    if ! createdb --no-password --maintenance-db=postgres --template=template0 "$target" >/dev/null 2>&1; then
        fail 'Could not create target database; it may already exist or creation was denied'
        return 1
    fi
    if ! pg_restore --no-password --single-transaction --no-owner --no-privileges \
            --dbname="$target" "$dir/database.dump" >/dev/null 2>&1; then
        fail 'Restore transaction rolled back; the new target database was left in place'
        return 1
    fi
    log "Restore succeeded: $name -> $target"
}

if [[ ! -d $backup_dir || ! -w $backup_dir ]]; then
    fail 'The private backup volume is unavailable or not writable'
    exit 1
fi

case ${1:-schedule} in
    schedule) : "${PGDATABASE:?Set the source PGDATABASE}"; schedule ;;
    backup) : "${PGDATABASE:?Set the source PGDATABASE}"; with_lock backup ;;
    list) with_lock list_backups ;;
    restore)
        [[ $# == 3 ]] || { fail 'Usage: restore BACKUP_ID NEW_DATABASE'; exit 1; }
        : "${PGDATABASE:?Set the source PGDATABASE}"
        with_lock restore "$2" "$3"
        ;;
    *) fail 'Usage: schedule | backup | list | restore BACKUP_ID NEW_DATABASE'; exit 1 ;;
esac
