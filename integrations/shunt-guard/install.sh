#!/bin/sh
# Grey deploy shunt-guard. Never touches /jffs/scripts/gcloud-shunt.
# Usage: /bin/sh install.sh            (all targets start in policy mode, default observe)
set -eu
set -o pipefail
umask 077
case "$0" in */*) src=${SG_SRC:-${0%/*}} ;; *) src=${SG_SRC:-.} ;; esac
export PATH=${SG_PATH:-/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin}
dest=${SG_DEST:-/jffs/scripts/shunt-guard}
hook=${SG_HOOK:-/jffs/scripts/services-start}
state=${SG_STATE:-/tmp/fss-shunt-guard}
line="/bin/sh $dest/boot.sh"
ts=${SG_BACKUP_TS:-$(date '+%Y%m%d-%H%M%S')}
fail() { echo "$1" >&2; exit 1; }

[ ! -e "$dest" ] || fail "destination exists: $dest"
[ -f "$hook" ] && [ ! -L "$hook" ] || fail "missing regular services-start hook"
if grep -Fq "$line" "$hook"; then fail "services-start already references shunt-guard"; fi
if cru l 2>/dev/null | grep -q '#fss_shunt_guard#'; then fail "cron tag fss_shunt_guard already exists"; fi

for f in policy.json lib.sh catalog.sh probe_runner.sh probes.sh policy_eval.sh commit.sh monitor.sh anytls_guard.sh boot.sh install.sh rollback.sh; do
    [ -f "$src/$f" ] || fail "missing source file: $f"
done
for f in lib.sh catalog.sh probe_runner.sh probes.sh policy_eval.sh commit.sh monitor.sh anytls_guard.sh boot.sh install.sh rollback.sh; do
    /bin/sh -n "$src/$f" || fail "syntax check failed: $f"
done
jq -e 'type == "object" and (.targets | type) == "object" and (.targets | length) > 0' "$src/policy.json" >/dev/null 2>&1 ||
    fail "policy.json invalid"
jq -e '[.targets[] | (.mode // .global.default_mode // "observe")] | all(. == "observe" or . == "auto" or . == "off")' "$src/policy.json" >/dev/null 2>&1 ||
    fail "policy.json has invalid target mode"

mkdir "$dest" || fail "cannot create $dest"
backup="$dest/backup-$ts"
mkdir -p "$backup/dbus" || fail "cannot create backup"
cp -p "$hook" "$backup/services-start.before" || fail "cannot back up services-start"
for k in ss_basic_shunt_rules ss_basic_shunt_custom_presets ss_basic_shunt_default_node \
         ss_basic_shunt_default_node_identity fss_node_current fss_node_current_identity \
         ssconf_basic_node ss_basic_shunt_rule_ts; do
    v=$(dbus get "$k" 2>/dev/null || true)
    printf '%s' "$v" > "$backup/dbus/$k"
done
# Record the legacy tree so rollback/audit can prove it was never modified.
legacy=${SG_LEGACY_DEST:-/jffs/scripts/gcloud-shunt}
if [ -d "$legacy" ]; then
    ( cd "$legacy" && find . -type f 2>/dev/null | LC_ALL=C sort | while IFS= read -r f; do sha256sum "$f" 2>/dev/null || :; done ) \
        > "$backup/gcloud-shunt.manifest" 2>/dev/null || :
fi

for f in lib.sh catalog.sh probe_runner.sh probes.sh policy_eval.sh commit.sh monitor.sh anytls_guard.sh boot.sh install.sh rollback.sh; do
    cp "$src/$f" "$dest/$f" || fail "copy failed: $f"
    chmod 700 "$dest/$f"
done
cp "$src/policy.json" "$dest/policy.json" || fail "copy failed: policy.json"
if [ -n "${SG_CRON_MINUTES:-}" ]; then
    case "$SG_CRON_MINUTES" in
        *[!0-9,]*|'') fail "invalid SG_CRON_MINUTES" ;;
    esac
    jq --arg m "$SG_CRON_MINUTES" '.schedule.cron_minutes = $m' "$dest/policy.json" > "$dest/policy.json.new" &&
        mv "$dest/policy.json.new" "$dest/policy.json" || fail "cannot apply schedule override"
fi
chmod 600 "$dest/policy.json"

next="$dest/services-start.new"
cp -p "$hook" "$next" || fail "cannot stage services-start"
[ -z "$(tail -c 1 "$next" 2>/dev/null)" ] || printf '\n' >> "$next"
printf '%s\n' "$line" >> "$next"
/bin/sh -n "$next" || { rm -f "$next"; fail "services-start syntax check failed"; }
cmp -s "$hook" "$backup/services-start.before" || { rm -f "$next"; fail "hook changed during install"; }
mv "$next" "$hook" || fail "cannot update services-start"

if ! SG_HOME="$dest" SG_STATE="$state" SG_BOOT_POLICY="$dest/policy.json" /bin/sh "$dest/boot.sh" ensure ||
    ! cru l | grep -F "$dest/monitor.sh auto" | grep -q '#fss_shunt_guard#'; then
    cru d fss_shunt_guard >/dev/null 2>&1 || :
    cp -p "$backup/services-start.before" "$hook"
    fail "schedule registration failed"
fi
SG_HOME="$dest" /bin/sh "$dest/boot.sh" start
echo "installed backup=$backup"
echo "scheduled"
