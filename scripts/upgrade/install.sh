#!/bin/sh
# Source only the reviewed planning and atomic-copy functions from the pinned release.
set -e
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
T=/tmp/f368
R=/jffs/f368
DIR=$T/shadowsocks
P=$T/plan
cd "$DIR"
[ "$(cat .valid):$(cat ss/version)" = hnd:3.6.8 ]
[ "$(dbus get ss_basic_pkg_arch):$(dbus get ss_basic_pkg_type)" = hnd:full ]
[ "$(dbus get ss_basic_version_local):$(dbus get fss_data_schema)" = 3.6.6:2 ]
sha256sum -c "$T/payload.sha256" >"$T/pkg.result"
. "$T/functions.sh"
jf=$(mount | awk '$3=="/jffs"{print $5;exit}')
dfstype=$(mount | awk '$3=="/data"{print $5;exit}')
[ "$jf:$dfstype" = ubifs:ubifs ]
jl=$(get_ubi_leb_size /jffs)
dl=$(get_ubi_leb_size /data)
free=$(mount_available_kb /data)
jfree=$(mount_available_kb /jffs)
plan() {
    # This deployment already uses package curl, jq and all ten offloaded binaries.
    for b in $FSS_DATA_OFFLOAD_BINS; do
        test "$(readlink /koolshare/bin/"$b")" = "/data/$b" || return 1
    done
    entropy=0
    system_has_entropy_daemon && entropy=1
    plan_manifest_install "$DIR" "$DIR/bin/jq" 0 "$entropy" 0 "$jf" "$jl" "$dfstype" "$dl" "$free" 1 "$P" || return 1
    . "$P/plan_summary.env"
    cat "$P/plan_summary.env"
    # No unplanned deletion. Offloaded links may be listed by the planner.
    [ ! -s "$P/obsolete_data.list" ] || return 1
    while read -r item; do
        [ -L "$item" ] && grep -Fxq "$(readlink "$item")" "$P/planned_data_paths.set" || return 1
    done <"$P/obsolete_jffs.list"
    awk -v entropy="$entropy" -F '\t' '
        NR==FNR {if($0!~/^#/ && !(entropy==1 && $1=="bin/haveged")){expect[$1]=$2; hashes[$1]=$4; sizes[$1]=$3; count++} next}
        NF!=8 || ($2!="KEEP" && $2!="WRITE") || !($3 in expect) || expect[$3]!=$4 || done[$3]++ || hashes[$3]!=$7 || sizes[$3]!=$6{exit 1}
        $1=="data" && $5=="/data/" substr($4,5) && $4~/^bin\// {data++; next}
        $1!="jffs" || $5!="/koolshare/" $4 {exit 1}
        END{if(data!=10 || FNR!=count)exit 1}
    ' .size_manifest "$P/plan_actions.tsv" || return 1
    [ "$jfree" -gt $((PLAN_JFFS_WRITE_KB+2048)) ] || return 1
    [ "$free" -gt $((PLAN_DATA_NET_KB+2048)) ] || return 1
    while read -r m action src dst path raw md bytes; do
        [ ! -L "$path" ] || return 1
        case "$path" in
            /data/*) [ "$(readlink "/koolshare/$dst")" = "$path" ] || return 1
                     [ "$action" = KEEP ] || [ "$free" -gt $((2048+(bytes+1023)/1024)) ] || return 1 ;;
            /koolshare/*) case "$(readlink -f "${path%/*}")" in /jffs/.koolshare/*) ;; *) return 1;; esac ;;
            *) return 1 ;;
        esac
    done < "$P/plan_actions.tsv"
    sha256sum "$P/plan_actions.tsv" >"$T/plan.sha256"
}
case "$1" in
preflight)
    /bin/sh "$R/acl.sh" session
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    plan ;;
install)
    [ -f "$R/pending" ] && [ ! -e "$R/rolling" ] || exit 1
    [ -z "$(pidof xray anytls-zig smartdns || :)" ]
    sha256sum -c "$T/plan.sha256"
    receipt=/koolshare/ss/.installed_sizes
    echo '# format=1' >"$receipt.new"
    echo '# fs: jffs=ubifs data=ubifs' >>"$receipt.new"
    while read -r m action src dst path raw md bytes; do
        if [ "$action" = WRITE ]; then
            size=$(((bytes+1023)/1024))
            [ "$(mount_available_kb "/$m")" -gt $((size+2048)) ] || exit 13
            [ -f "$src" ] && [ ! -L "$path" ] || exit 14
            atomic_install_file "$src" "$path" "$(manifest_file_mode "$dst")" "$size" "/$m"
        fi
        [ "$(md5sum "/koolshare/$dst"|cut -d' ' -f1)" = "$md" ] || exit 15
        printf '%s\t%s\t%s\t%s\n' "$m" "$path" "$raw" "$bytes" >>"$receipt.new"
    done < "$P/plan_actions.tsv"
    mv "$receipt.new" "$receipt"
    sync
    (cd /koolshare && sha256sum -c "$T/live.sha256") >"$T/deployed"
    dbus set ss_basic_version_local=3.6.8
    dbus set softcenter_module_shadowsocks_version=3.6.8
    /bin/sh "$R/ws.sh"
    ;;
*) exit 2 ;;
esac
