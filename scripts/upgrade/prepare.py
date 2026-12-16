"""Build a private upgrade staging tree. Do not execute the legacy install entry."""
import gzip
import hashlib
import shutil
import subprocess
import tempfile
from payload import stage, root, official, extract, check, digest


def replace(text, old, new):
    check(text.count(old) == 1, 'Patch context mismatch: '+old[:60])
    return text.replace(old, new)


def patch(name):
    return (root/'patches'/name).read_text()


def build(dst):
    extract()
    shutil.copytree(official, dst/'shadowsocks')
    tree = dst/'shadowsocks'
    changes = {}

    def write(name, content):
        p = tree/name
        p.write_text(content)
        p.chmod(0o755)
        subprocess.run(['sh','-n',p], check=True)
        changes[name] = digest(p)

    write('scripts/f364-vowifi', patch('vowifi-bypass/f364-vowifi'))
    write('scripts/ss_runtime_nodes.sh', patch('airport-dns/ss_runtime_nodes.sh'))
    s = (official/'ss/ssconfig.sh').read_text()
    s = replace(s,'apply_ss() {\n',patch('airport-dns/hot.sh')+'\napply_ss() {\n'+patch('airport-dns/preflight.sh'))
    line = 'append_if_not_exists mangle -A SHADOWSOCKS -p udp -m set --match-set ignlist dst -j RETURN\n'
    s = replace(s,line,line+'\t/koolshare/scripts/f364-vowifi apply || echo_date "VoWiFi exception unavailable"\n')
    old = 'if [ "${ss_basic_mode}" = "7" ] && [ "${shunt_hot_restart}" != "1" ] && ! should_bootstrap_dns_before_proxy; then'
    s = replace(s,old,'''if f368_ordered; then
        f368_start "$prepped_airport_servers" || return 1
        bootstrap_dns_first=1
        xray_wait_pending=1
    elif '''+old[3:])
    # Upstream 3.6.7+ same-plan DNS hot reload also needs the dnsmasq restart.
    old = '''\t\tif [ "${_rdns_port}" != "53" ]; then
\t\t\t_rdns_dm_pids=$(pidof dnsmasq 2>/dev/null || true)
\t\t\t[ -z "${_rdns_dm_pids}" ] || kill -HUP ${_rdns_dm_pids} >/dev/null 2>&1 || true
\t\tfi
'''
    s = replace(s,old,'''\t\tif [ "${_rdns_bin}" = "smartdns" ] && [ "${_rdns_port}" = "7913" ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then
\t\t\t_rdns_dm_pids=$(pidof dnsmasq 2>/dev/null || true)
\t\t\tservice restart_dnsmasq >/dev/null 2>&1 || return 1
\t\t\tlocal _rdns_wait=0
\t\t\tuntil [ "$(pidof dnsmasq)" != "${_rdns_dm_pids}" ] && fss_named_listener udp 53 dnsmasq local4 >/dev/null; do
\t\t\t\t_rdns_wait=$((_rdns_wait+1)); [ "${_rdns_wait}" -lt 100 ] || return 1
\t\t\t\tusleep 100000
\t\t\tdone
\t\telif [ "${_rdns_port}" != "53" ]; then
\t\t\t_rdns_dm_pids=$(pidof dnsmasq 2>/dev/null || true)
\t\t\t[ -z "${_rdns_dm_pids}" ] || kill -HUP ${_rdns_dm_pids} >/dev/null 2>&1 || true
\t\tfi
''')
    old = '''\t# Also clear dnsmasq cache if user ever had custom cache-size
\tlocal dm_pids=""
\tdm_pids=$(pidof dnsmasq 2>/dev/null || true)
\t[ -z "${dm_pids}" ] || kill -HUP ${dm_pids} >/dev/null 2>&1 || true
'''
    s = replace(s,old,'''\t# Also clear dnsmasq cache if user ever had custom cache-size
\tlocal dm_pids="" dm_wait=0
\tdm_pids=$(pidof dnsmasq 2>/dev/null || true)
\tif [ "${ss_basic_dns_serverx:-0}" = "0" ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then
\t\tservice restart_dnsmasq >/dev/null 2>&1 || return 1
\t\tuntil [ "$(pidof dnsmasq)" != "${dm_pids}" ] && fss_named_listener udp 53 dnsmasq local4 >/dev/null; do
\t\t\tdm_wait=$((dm_wait+1)); [ "${dm_wait}" -lt 100 ] || return 1
\t\t\tusleep 100000
\t\tdone
\telse
\t\t[ -z "${dm_pids}" ] || kill -HUP ${dm_pids} >/dev/null 2>&1 || true
\tfi
''')
    write('ss/ssconfig.sh',s)
    s = (official/'scripts/ss_partial_apply.sh').read_text()
    line = '\thook="-p udp -j $prefix"'
    s = replace(s,line,'\tif [ "$family" = 4 ]; then /koolshare/scripts/f364-vowifi emit >> "$dir/4.mangle.new" || return 1; fi\n'+line)
    write('scripts/ss_partial_apply.sh',s)
    s = (official/'scripts/ss_node_shunt.sh').read_text()
    s = replace(s,'\t\tif (target == "" || target == "DIRECT" || target == "REJECT") next\n',patch('recording-routing/dns.awk'))
    old = r'if (value !~ /^[a-z0-9._-]+(\.[a-z0-9._-]+)+$/) return ""'
    s = replace(s,old,old.replace(') return', ' && !(lower ~ /^(domain:|domain-suffix,)/ && value ~ /^[a-z0-9]+(-+[a-z0-9]+)*$/)) return'))
    write('scripts/ss_node_shunt.sh',s)
    s = (official/'scripts/ss_shunt_hot_reload.sh').read_text()
    core = (official/'ss/ssconfig.sh').read_text()
    dns = core[core.index('smartdns_write_chnlist_noipset_domains()'):core.index('smartdns_generate_runtime_conf()')]
    s = replace(s,'hot_sync_dns() (',dns+'hot_sync_dns() (')
    line = 'touch "$pending" && mv -f "$next" /tmp/black_list.txt || return 1'
    s = replace(s,line,line+'''
    if [ "$bin" = smartdns ]; then
        smartdns_write_chnlist_noipset_domains /tmp/smartdns_chnlist_noipset.txt "$FSS_SHUNT_RUNTIME_PROXY_FILE" || return 1
    fi''')
    s = replace(s,'hot_apply_transaction() {\n','hot_apply_transaction() {\n'+patch('airport-dns/preflight.sh'))
    # hot_rollback must restore the shared sidecar as well as the Xray handler.
    line = 'fss_shunt_merge_and_reload_anytls_sidecar "$artifact/nodes/${id}_anytls_endpoint.json" || return 1'
    s = replace(s,line,'''if [ ! -e "$HOT_WORK/sidecar.saved" ]; then
                    if [ -s /tmp/anytls_shunt.json ]; then
                        cp /tmp/anytls_shunt.json "$HOT_WORK/sidecar.saved" || return 1
                    else
                        : > "$HOT_WORK/sidecar.saved" || return 1
                    fi
                fi
                '''+line)
    line = 'hot_remove_added && hot_stop_helpers "$HOT_WORK/helpers" || rc=1'
    s = replace(s,line,line+'''
        if [ "$rc" = 0 ] && [ -e "$HOT_WORK/sidecar.saved" ]; then
            hot_copy "$HOT_WORK/sidecar.saved" /tmp/anytls_shunt.json && fss_shunt_start_anytls_sidecar || rc=1
        fi''')
    # HUP alone leaves outstanding LAN queries waiting for the previous backend.
    s = replace(s,'[ -z "$pids" ] || kill -HUP $pids || return 1','''if [ "$bin" = smartdns ] && [ "$port" = 7913 ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then
            service restart_dnsmasq >/dev/null 2>&1 || return 1
            i=0
            until [ "$(pidof dnsmasq)" != "$pids" ] && fss_named_listener udp 53 dnsmasq local4 >/dev/null; do
                i=$((i+1)); [ "$i" -lt 100 ] || return 1
                usleep 100000
            done
        else
            [ -z "$pids" ] || kill -HUP $pids || return 1
        fi''')
    write('scripts/ss_shunt_hot_reload.sh',s)
    s = (official/'scripts/ss_base.sh').read_text()
    end = "\n\t' \"${config_file}\" >\"${temp_file}\") && mv -f \"${temp_file}\" \"${config_file}\"; then"
    s = replace(s,end,'\n'+patch('recording-routing/priority.jq')+end)
    write('scripts/ss_base.sh',s)
    installer = (official/'install.sh').read_text()
    lib = installer[installer.index('mount_available_kb()'):installer.index('write_installed_sizes_receipt()')]
    lib += installer[installer.index('FSS_DATA_OFFLOAD_BINS="'):installer.index('estimate_reclaimable_data_kb()')]
    (dst/'functions.sh').write_text(lib)
    (dst/'live.sha256').write_text(''.join(f'{v}  {k}\n' for k,v in changes.items()))
    m = tree/'.size_manifest'
    rows = [line for line in m.read_text().splitlines() if line.split('\t')[0] not in changes]
    for k in changes:
        data = (tree/k).read_bytes()
        n, g = len(data), len(gzip.compress(data,mtime=0))
        pages = (n+4095)//4096
        # Same conservative estimates as measure_single_file_fs_bytes.
        j = min(n+pages*68+128,int(g*1.06)+pages*40+128)
        u = min(n+pages*48+240,int(g*1.16)+pages*32+240)
        rows.append(f'{k}\t{k}\t{n}\t{hashlib.md5(data).hexdigest()}\t{4096*pages}\t{j}\t{u}')
    m.write_text('\n'.join(rows)+'\n')
    (dst/'payload.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(tree)}\n'
                                             for p in sorted(tree.rglob('*')) if p.is_file()))
    shutil.copy(root/'scripts/upgrade/usage.awk', dst)
    for p in (root/'scripts/upgrade').glob('*.sh'):
        subprocess.run(['sh','-n',p],check=True)
        shutil.copy(p,dst)
    (dst/'tools.sha256').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(dst.iterdir()) if p.is_file()))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        d = stage/tmp/'bundle'
        build(d)
        out = stage/'bundle'
        if out.exists():
            shutil.rmtree(out)
        d.rename(out)
        print(out)
