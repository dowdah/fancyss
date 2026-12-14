"""Generate a small, hash-checked overlay. Never modify the source tarball."""
from pathlib import Path
import hashlib
import json
import subprocess
import tarfile
root=Path(__file__).resolve().parents[2]
lock=json.loads((root/'scripts/migration/upstream-364.lock.json').read_text())
stage=root/'.cache/364'
pkg=stage/Path(lock['package']).name
digest=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
if digest(pkg)!=lock['sha256']:
    raise SystemExit('Package SHA-256 mismatch')
overlay=stage/'overlay'
overlay.mkdir(exist_ok=True)
official=stage/'official/shadowsocks'
if not official.exists():
    with tarfile.open(pkg) as tf:
        tf.extractall(official.parent,filter='data')
outputs=set()
inputs={}
def source(path):
    content=(official/path).read_bytes()
    with tarfile.open(pkg) as tf:
        original=tf.extractfile('shadowsocks/'+path).read()
    if original!=content:
        raise SystemExit('Unclean package '+path)
    inputs[path]=digest(official/path)
    return content.decode()
def replace(text,old,new):
    if text.count(old)!=1: raise SystemExit('Patch context mismatch '+old)
    return text.replace(old,new)
def write(path,s):
    p=overlay/path
    outputs.add(p)
    p.parent.mkdir(exist_ok=True,parents=True)
    if p.is_symlink(): raise SystemExit('Unexpected overlay link')
    p.write_text(s)
    p.chmod(0o755)
    subprocess.run(['sh','-n',p],check=True)
def patch(name):
    return (root/'patches'/name).read_text()
write('scripts/f364-vowifi',patch('vowifi-bypass/f364-vowifi'))
write('scripts/ss_runtime_nodes.sh',patch('airport-dns/ss_runtime_nodes.sh'))
s=source('ss/ssconfig.sh')
s=replace(s,'apply_ss() {\n','apply_ss() {\n'+patch('airport-dns/preflight.sh'))
line='append_if_not_exists mangle -A SHADOWSOCKS -p udp -m set --match-set ignlist dst -j RETURN\n'
s=replace(s,line,line+'\t/koolshare/scripts/f364-vowifi apply || echo_date "VoWiFi exception unavailable"\n')
s=replace(s,'apply_ss() {',patch('airport-dns/sequence.sh')+'\napply_ss() {')
old='if [ "${ss_basic_mode}" = "7" ] && [ "${shunt_hot_restart}" != "1" ] && ! should_bootstrap_dns_before_proxy; then'
s=replace(s,old,'''if f364_ordered_dns; then
        f364_start_ordered "$prepped_airport_servers" || return 1
        bootstrap_dns_first=1
        xray_wait_pending=1
    '''+'elif '+old[3:])
write('ss/ssconfig.sh',s)
s=source('scripts/ss_partial_apply.sh')
line='\thook="-p udp -j $prefix"'
s=replace(s,line,'\tif [ "$family" = 4 ]; then /koolshare/scripts/f364-vowifi emit >> "$dir/4.mangle.new" || return 1; fi\n'+line)
write('scripts/ss_partial_apply.sh',s)
s=source('scripts/ss_node_shunt.sh')
s=replace(s,'\t\tif (target == "" || target == "DIRECT" || target == "REJECT") next\n',patch('recording-routing/dns.awk'))
old=r'if (value !~ /^[a-z0-9._-]+(\.[a-z0-9._-]+)+$/) return ""'
s=replace(s,old,old.replace(') return', ' && !(lower ~ /^(domain:|domain-suffix,)/ && value ~ /^[a-z0-9]+(-+[a-z0-9]+)*$/)) return'))
write('scripts/ss_node_shunt.sh',s)
s=source('install.sh')
# Skip unrelated firmware cleanups, global permission changes and stale base64 repair.
s=s[:s.index('\n\tcleanup_jffs_install_tmp\n')]+s[s.index('\n\t# package modify\n'):]
s=replace(s,'\tset_skin\n','\t: # Preserve firmware settings\n')
s=replace(s,'\tchmod 755 /koolshare/bin/* >/dev/null 2>&1','\tchmod 755 /koolshare/scripts/f364-vowifi')
s=replace(s,'\t\tnormalize_schema2_anytls_pass_after_install "旧版 AnyTLS 数据纠偏"','\t\t: # Verified raw AnyTLS credentials')
s=replace(s,'\t# stop first\n','''    if [ "${F364_PREFLIGHT:-0}" = 1 ]; then
        echo "space_kib available=$PRE_SPACE_AVAL reclaim=$PRE_SPACE_RECLAIM required_with_margin=$PRE_SPACE_NEED"
        exit 0
    fi
    # The guarded wrapper has stopped the legacy stack. Do not start until verified.
''')
s=replace(s,'local ENABLE=$(dbus get ss_basic_enable)','local ENABLE=0')
s=replace(s,'\tchmod 755 /koolshare/scripts/ss* >/dev/null 2>&1','\tchmod 755 /koolshare/scripts/ss_* >/dev/null 2>&1')
write('migrate.sh',s)
if any(p.is_symlink() or (not p.is_dir() and p not in outputs) for p in overlay.rglob('*')):
    raise SystemExit('Stale file or link in overlay')
(stage/'before.sha256').write_text(''.join(f'{v}  {k}\n' for k,v in inputs.items()))
(stage/'after.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(overlay)}\n' for p in sorted(overlay.rglob('*')) if p.is_file()))
(stage/'live.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(overlay)}\n' for p in sorted(overlay.rglob('*')) if p.is_file() and p.name!='migrate.sh'))
