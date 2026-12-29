#!/bin/sh
# Remove shunt-guard from services-start/cron without deleting its files or
# /jffs/scripts/gcloud-shunt. Optional: --restore-dbus restores the 8-key snapshot.
set -eu
set -o pipefail
umask 077
export PATH=${SG_PATH:-/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin}
dest=${SG_DEST:-/jffs/scripts/shunt-guard}
hook=${SG_HOOK:-/jffs/scripts/services-start}
state=${SG_STATE:-/tmp/fss-shunt-guard}
legacy=${SG_LEGACY_DEST:-/jffs/scripts/gcloud-shunt}
line="/bin/sh $dest/boot.sh"
restore_dbus=0
[ "${1:-}" = "--restore-dbus" ] && restore_dbus=1
fail() { echo "$1" >&2; exit 1; }

cru d fss_shunt_guard >/dev/null 2>&1 || :

if [ -f "$hook" ] && [ ! -L "$hook" ]; then
    if grep -Fqx "$line" "$hook"; then
        tmp="$dest/services-start.rollback.$$"
        cp -p "$hook" "$tmp" || fail "cannot stage services-start"
        grep -Fvx "$line" "$hook" > "$tmp" || :
        /bin/sh -n "$tmp" || { rm -f "$tmp"; fail "services-start syntax check failed"; }
        mv "$tmp" "$hook" || fail "cannot rewrite services-start"
    fi
fi

if [ -s "$state/watch.pid" ]; then
    pid=$(cat "$state/watch.pid" 2>/dev/null || true)
    case "$pid" in
        ''|*[!0-9]*) ;;
        *)
            if [ -r "/proc/$pid/cmdline" ] && tr '\0' ' ' < "/proc/$pid/cmdline" | grep -Fq "$dest/boot.sh"; then
                kill "$pid" 2>/dev/null || :
            fi
            ;;
    esac
    rm -f "$state/watch.pid"
fi

if [ "$restore_dbus" = 1 ]; then
    backup=""
    for d in "$dest"/backup-*; do
        [ -d "$d/dbus" ] && backup=$d
    done
    [ -n "$backup" ] || fail "no dbus backup found"
    for k in ss_basic_shunt_rules ss_basic_shunt_custom_presets ss_basic_shunt_default_node \
             ss_basic_shunt_default_node_identity fss_node_current fss_node_current_identity \
             ssconf_basic_node ss_basic_shunt_rule_ts; do
        [ -f "$backup/dbus/$k" ] || continue
        v=$(cat "$backup/dbus/$k")
        if [ -n "$v" ]; then dbus set "$k=$v"; else dbus remove "$k" >/dev/null 2>&1 || dbus set "$k="; fi
    done
    echo "restored_dbus backup=$backup"
fi

if [ -f "$legacy/boot.sh" ]; then
    /bin/sh "$legacy/boot.sh" start >/dev/null 2>&1 || :
fi
echo "rolled_back"
