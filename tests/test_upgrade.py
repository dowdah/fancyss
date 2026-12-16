import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
B=ROOT/'.cache/368/bundle'
T=B/'shadowsocks'
U=ROOT/'scripts/upgrade'


def func(script, name):
    start=script.index(name+'() {')
    return script[start:script.index('\n}',start)+2]+'\n'


class Upgrade(unittest.TestCase):
    def test_targets(self):
        seen=set()
        for line in (T/'.size_manifest').read_text().splitlines():
            if line.startswith('#'):
                continue
            src,dst,n,h,*sizes=line.split('\t')
            self.assertNotIn(dst,seen)
            seen.add(dst)
            data=(T/src).read_bytes()
            self.assertEqual(int(n),len(data))
            self.assertEqual(hashlib.md5(data).hexdigest(),h)
            self.assertEqual(len(sizes),3)
        self.assertTrue({'scripts/f364-vowifi','scripts/ss_runtime_nodes.sh','scripts/ss_chinadns_cache.sh','bin/timeout-zig','bin/dns_cache_mgr'}<=seen)
        self.assertNotIn('bin/isutf8',seen)
        code=(B/'functions.sh').read_text()+(U/'install.sh').read_text()
        for term in ('ssconfig.sh restart','ssconfig.sh stop','/jffs/wglist','normalize_schema2','sh install.sh','install_now()'):
            self.assertNotIn(term,code)
        self.assertIn('plan_manifest_install',code)
        self.assertIn('atomic_install_file',code)
        self.assertIn('PLAN_DATA_NET_KB+2048',code)
        self.assertIn('PLAN_JFFS_WRITE_KB+2048',code)
        self.assertIn('sha256sum -c "$T/payload.sha256"',code)

    def test_acl_order(self):
        core=(T/'ss/ssconfig.sh').read_text()
        self.assertIn('append_default_acl4',core)
        partial=(T/'scripts/ss_partial_apply.sh').read_text()
        for code in (core,partial):
            self.assertNotIn('/jffs/f366/',code)
            self.assertNotIn('/jffs/f368/',code)
            self.assertNotIn('acl.sh staged',code)
        self.assertIn('f364-vowifi emit',partial)
        check=func((U/'acl.sh').read_text(),'check')
        for proto,port in [('tcp',0),('udp',0),('udp',443)]:
            allow=f'-A TEST -p {proto} -m mac --mac-source 02:00:00:00:00:01 '
            if port:
                allow+='-m udp --dport 443 '
            allow+='-j RETURN\n'
            jump='-A TEST -g SHADOWSOCKS_SHU\n'
            script=check+f'mac=02:00:00:00:00:01; check nat TEST {proto} {port}'
            ip_allow=f'-A TEST -s 192.0.2.1 -p {proto} '
            if port:
                ip_allow+='-m udp --dport 443 '
            ip_allow+='-j RETURN\n'
            ipmac_allow=f'-A TEST -s 192.0.2.1 -p {proto} -m mac --mac-source 02:00:00:00:00:01 '
            if port:
                ipmac_allow+='-m udp --dport 443 '
            ipmac_allow+='-j RETURN\n'
            for rules,ok in [(allow+jump,True),(jump,True),(jump+allow,False),
                             (allow.replace(':01',':02')+jump,True),
                             (allow.replace('02:00:00:00:00:01','02:00:00:00:00')+jump,False),
                             (allow+allow+jump,False),(ip_allow+jump,True),(ipmac_allow+jump,True),
                             ('-A TEST -s bad -j RETURN\n'+jump,False)]:
                self.assertEqual(subprocess.run(['sh','-c',script],input=rules,text=True).returncode==0,ok)
        base=(T/'scripts/ss_base.sh').read_text()
        test=''.join(func(base,n) for n in ['normalize_acl_match_mode','get_acl_match_mode','resolve_acl_mac'])+'''
normalize_acl_mac(){ echo "$1"; }
ss_acl_mac_1=02:00:00:00:00:01
acl_is_cidr_rule(){ return 1; }
for ss_acl_ip_1 in 192.0.2.1 192.0.2.2; do resolve_acl_mac 1; done
ss_acl_match_1=ip; if resolve_acl_mac 1; then exit 1; fi; true
'''
        self.assertEqual(subprocess.check_output(['sh','-c',test],text=True).splitlines(),['02:00:00:00:00:01']*2)

    def test_hot_sequence(self):
        src=(ROOT/'patches/airport-dns/hot.sh').read_text()
        f=src+'''
wait_async_xray_test(){ :; }
shunt_prev_xray_json=old
shunt_configs_equivalent(){ test "$equal" = 1; }
fss_shunt_start_anytls_sidecar(){ echo sidecar; }
fss_shunt_start_protocol_sidecars(){ :; }
kill_process(){ echo kill; }
start_xray_launch(){ echo launch; }
echo_date(){ :; }
usleep(){ :; }
f368_ready(){ test "$ready" = 1; }
start_dns_x(){ echo dns; }
fss_named_listener(){ return 0; }
restart_dnsmasq(){ echo forward; }
f368_start test'''
        for hot,equal,prefix in [(0,0,'launch'),(1,0,'kill launch'),(1,1,'sidecar')]:
            for ready in (0,1):
                run=subprocess.run(['sh','-c',f'shunt_hot_restart={hot};equal={equal};ready={ready}\n'+f],capture_output=True,text=True)
                self.assertEqual(run.returncode==0,bool(ready))
                self.assertEqual(run.stdout.split(),prefix.split()+(['dns','forward'] if ready else []))

    def test_hot_failures(self):
        src=(T/'scripts/ss_shunt_hot_reload.sh').read_text()
        with tempfile.TemporaryDirectory() as tmp:
            s=''.join(func(src,k) for k in ['hot_copy','hot_rollback','hot_apply_transaction','hot_change'])
            s=s.replace('/tmp/anytls_shunt.json',tmp+'/sidecar').replace('/jffs/scripts/airport-node-dns.sh',tmp+'/absent')
            s+='''
HOT_STATE_DIR=$PWD
HOT_WORK=$PWD/pending
XRAY_CONFIG=$PWD/live
FSS_SHUNT_RUNTIME_PROXY_FILE=$PWD/domains
hot_log(){ :; }
apply_progress(){ :; }
hot_require_ready(){ :; }
hot_core_id(){ echo 42; }
hot_save_fields(){ echo new >"$1"; }
hot_restore_fields(){ cp "$1" db; }
hot_render_rules(){ echo new >"$HOT_WORK/next.domains"; test "$fail" != invalid; }
hot_check_live_rules(){ cmp -s "$1" rules; }
hot_prepare_outbounds(){ echo 1 >"$HOT_WORK/missing"; echo new >"$HOT_WORK/next.json"; }
hot_backup(){ cp live "$HOT_WORK/old.json"; cp core "$HOT_WORK/core"; }
hot_add_outbounds(){ cp sidecar "$HOT_WORK/sidecar.saved"; echo new >sidecar; echo tag >"$HOT_WORK/added"; test "$fail" != helper; }
hot_replace_rules(){ cp "$1" rules; test "$fail" != api || test "$1" = "$HOT_WORK/old.json"; }
hot_publish(){ basename "$1" >domains; test "$fail" != publish || test "$1" = "$HOT_WORK/old"; }
hot_sync_dns(){ cp domains dns; test "$fail" != dns || grep -qx old dns; }
hot_remove_added(){ :; }
hot_stop_helpers(){ :; }
fss_shunt_start_anytls_sidecar(){ cmp -s sidecar live; }
echo 42 >core
for file in live applied rules db stamps dns domains sidecar;do echo old >"$file";done
if [ "$fail" = interrupted ];then mkdir pending; hot_backup; echo new >rules; touch pending/routing; cp applied pending/old.fields; fail=invalid;fi
if hot_change apply; then exit 4;fi
[ ! -d pending ] || exit 5
for file in live applied rules db stamps dns domains sidecar;do grep -qx old "$file"||exit 6;done'''
            for cause in ['invalid','helper','api','dns','publish','interrupted']:
                subprocess.run(['sh','-c','fail='+cause+'\n'+s],cwd=tmp,check=True)


    def test_priority(self):
        import json
        src=(T/'scripts/ss_base.sh').read_text()
        f=src[src.index('fss_xray_update_runtime_config(){'):]
        f=f[:f.index('\n}')+2]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config'
            rules=[dict(ruleTag='fss_socks_in',outboundTag='proxy11'),
                   dict(ruleTag='fss_internal_direct_site',outboundTag='direct'),
                   dict(ruleTag='fss_internal_proxy_site',domain=['domain:graph.microsoft.com','domain:livefilestore.com'],outboundTag='proxy11'),
                   dict(ruleTag='fss_cm_recording_body_domain',domain=['domain:livefilestore.com'],outboundTag='direct'),
                   dict(ruleTag='fss_default',outboundTag='proxy11')]
            for group in [rules, rules[:3]+rules[4:], []]:
                inp=dict(outbounds=[])
                if group:
                    inp['routing']=dict(rules=group)
                p.write_text(json.dumps(inp))
                for _ in range(2):
                    subprocess.run(['sh','-c','run(){ "$@"; }\n'+f+'\nfss_xray_update_runtime_config config'],cwd=d,check=True)
                    data=json.loads(p.read_text())
                    if group==rules:
                        self.assertEqual(data['routing']['rules'],[rules[i] for i in (0,1,3,2,4)])
                    else:
                        self.assertEqual(data,inp)

    def test_dns_reload_boundary(self):
        hot=(T/'scripts/ss_shunt_hot_reload.sh').read_text()
        section=hot[hot.index('hot_sync_dns() ('):hot.index('hot_stop_helpers() {')]
        self.assertLess(section.index('cmp -s'),section.index('kill $pids'))
        self.assertLess(section.index('smartdns_write_chnlist_noipset_domains'),section.index('kill $pids'))
        self.assertLess(section.index('until fss_listener_owners'),section.index('service restart_dnsmasq'))
        self.assertLess(section.index('fss_named_listener udp 53'),section.index('rm -f "$pending"'))
        self.assertIn('AIRPORT_DNS_PREFLIGHT_FAILED',func(hot,'hot_apply_transaction'))

    def test_health_uses_lan_and_session(self):
        script=(U/'guard.sh').read_text()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'pending').touch()
            (d/'identity').write_text('unchanged\n')
            (d/'identity.sh').write_text('echo unchanged\n')
            (d/'acl.sh').write_text('test "$1" = session && test "$SSH_CONNECTION" = lan\n')
            cmd=func(script,'health')+'''
R=$PWD
expired(){ return 1; }
dbus(){ case "$2" in ss_basic_version_local)echo 3.6.8;;ss_basic_status)echo 1;;*)echo 0;;esac; }
pidof(){ echo 1; }
curl(){ echo 20; }
export SSH_CONNECTION="$1"
url=http://example.invalid/baseline.enc
health'''
            for last,session,ok in [(10,'wrong',False),(21,'lan',False),(10,'lan',True)]:
                (d/'last').write_text(str(last))
                result=subprocess.run(['sh','-c',cmd,'check',session],cwd=d,capture_output=True)
                self.assertEqual(result.returncode==0,ok)
                self.assertEqual(int((d/'last').read_text()),20 if ok else last)


    def test_planner_rejects_unsafe_actions_and_small_partitions(self):
        # Run the actual planner policy against a synthetic upstream action table.
        text=(U/'install.sh').read_text()
        body=text[text.index("    # No unplanned deletion"):text.index('    while read -r m action')]
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            bins=[f'bin/sample{i}' for i in range(10)]
            manifest=['\t'.join([p,p,'512','digest','4096','100','100']) for p in bins]
            (d/'.size_manifest').write_text('\n'.join(manifest)+'\n')
            (d/'obsolete_data.list').touch()
            (d/'obsolete_jffs.list').touch()
            cmd='''P=.
PLAN_DATA_NET_KB=50
PLAN_JFFS_WRITE_KB=100
jfree=$1
free=$2
entropy=0
validate(){
'''+body+'}\nvalidate'
            actions=['\t'.join(['data','KEEP',p,p,'/data/'+p[4:],'512','digest','100']) for p in bins]
            for rows,jfree,free,ok in [
                (actions,4000,4000,True),
                (actions,2090,4000,False),
                (actions,4000,2050,False),
                (actions[:-1]+[actions[0]],4000,4000,False),
                ([actions[0].replace('/data/sample0','/data/other')]+actions[1:],4000,4000,False),
                ([actions[0].replace('digest','bad')]+actions[1:],4000,4000,False),
            ]:
                (d/'plan_actions.tsv').write_text('\n'.join(rows)+'\n')
                rc=subprocess.run(['sh','-c',cmd,'test',str(jfree),str(free)],cwd=d)
                self.assertEqual(rc.returncode==0,ok)
            (d/'obsolete_data.list').write_text('/data/unrelated\n')
            (d/'plan_actions.tsv').write_text('\n'.join(actions)+'\n')
            self.assertNotEqual(subprocess.run(['sh','-c',cmd,'test','4000','4000'],cwd=d).returncode,0)


    def test_backup_wrong_digest_and_missing_file(self):
        code=func((U/'snapshot.sh').read_text(),'fetch')
        # Simulate an unavailable transfer and a changed ciphertext without sockets.
        code=code.replace('sha256sum "$X/archive"','shasum -a 256 "$X/archive"')
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'url').write_text('http://example.invalid/baseline.enc')
            (d/'digest').write_text(hashlib.sha256(b'good').hexdigest())
            for data,ok in [('bad',False),('missing',False),('good',True)]:
                cmd='''set -e
R=$PWD; X=$PWD
curl(){ test "$kind" != missing || return 1; printf %s "$kind" >archive; }
'''+code+'\nkind="$1"; fetch'
                out=subprocess.run(['sh','-c',cmd,'check',data],cwd=tmp,capture_output=True)
                self.assertEqual(out.returncode==0,ok)

    def test_smartdns_child_exceptions(self):
        hot=(T/'scripts/ss_shunt_hot_reload.sh').read_text()
        helper=func(hot,'smartdns_write_chnlist_noipset_domains')
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'chnlist.txt').write_text('cn.bing.com\ndl.google.com\nplay.example.com\n')
            (d/'gfwlist.txt').write_text('bing.com\ngoogle.com\nexample.com\n')
            (d/'white_list.txt').write_text('play.example.com\n')
            (d/'explicit').write_text('dl.google.com\n')
            cmd=helper.replace('/tmp/',tmp+'/')+'\nsmartdns_write_chnlist_noipset_domains result explicit'
            subprocess.run(['sh','-c',cmd],cwd=tmp,check=True)
            self.assertEqual((d/'result').read_text().splitlines(),['cn.bing.com'])
            (d/'explicit').write_text('')
            subprocess.run(['sh','-c',cmd],cwd=tmp,check=True)
            self.assertEqual((d/'result').read_text().splitlines(),['cn.bing.com','dl.google.com'])


    def test_generated_ipv4_chains(self):
        core=(T/'ss/ssconfig.sh').read_text()
        base=(T/'scripts/ss_base.sh').read_text()
        partial=(T/'scripts/ss_partial_apply.sh').read_text()
        code=''.join(func(core, name) for name in [
            'get_action_chain','get_mode_name','factor','get_jump_mode',
            'acl_proxy_supports_udp','get_acl_udp_flag','get_acl_quic_flag',
            'get_acl_source_rule4','apply_acl_udp_rule','apply_acl_quic_filter_rule',
            'lan_access_control','apply_quic_block','dns_hijack_control','append_default_acl4'])
        code+=''.join(func(base,name) for name in ['normalize_acl_default_mode_raw',
            'resolve_acl_default_mode','is_legacy_acl_default_follow_profile',
            'resolve_acl_default_ports_raw','resolve_acl_default_udp_raw',
            'resolve_acl_ports','acl_is_cidr_rule','is_valid_acl_mac','normalize_acl_mac',
            'resolve_acl_mac','get_acl_ip_mark','normalize_acl_match_mode','get_acl_match_mode',
            'is_valid_acl_source','get_acl_rule_label'])
        code+=func(partial,'acl_collect_rule')
        code+=func(partial,'acl_stage_family').replace('/koolshare/scripts/f364-vowifi','voice')
        code+=func((U/'acl.sh').read_text(),'check')
        code+='''
dir=$PWD
mac=02:00:00:00:00:01
ss_acl_ip_1=192.0.2.1
ss_acl_mac_1="$mac"
ss_acl_port_1=80,443
ss_acl_mode_1=0
ss_acl_udp_1=0
ss_acl_quic_1=1
ss_acl_default_mode=follow
ss_acl_default_mode_format=2
ss_acl_default_ports=all
ss_acl_default_udp=1
ss_acl_default_quic=1
ss_basic_mode=7
ss_basic_dns_hijack=1
mangle=1
VLAN_INDEXS=0
get_runtime_proxy_mode(){ echo 7; }
get_acl_rule_indexes(){ echo 1; }
proxy_core_supports_udp(){ return 0; }
echo_date(){ :; }
append_if_not_exists(){ iptables -t "$@"; }
ifconfig(){ echo 'inet addr:192.0.2.254'; }
iptables(){ [ "$3" = -S ]; }
voice(){ if [ "$bypass" = lan ]; then echo '-A SHADOWSOCKS -i br0 -p udp -m multiport --dports 500,4500 -j RETURN'; fi; }
for bypass in off lan; do
    acl_stage_family 4 || exit 1
    check nat SHADOWSOCKS tcp 0 <4.nat.new || exit 2
    check nat SHADOWSOCKS_DNS_0 udp 0 <4.nat.new || exit 3
    check mangle SHADOWSOCKS udp 0 <4.mangle.new || exit 4
    check filter SHADOWSOCKS udp 443 <4.filter.new || exit 5
    grep -q -- '-g SHADOWSOCKS_SHU' 4.mangle.new || exit 6
    if [ "$bypass" = lan ]; then grep -q '500,4500' 4.mangle.new || exit 7; fi
done
'''
        with tempfile.TemporaryDirectory() as d:
            result=subprocess.run(['bash','-c',code],text=True,cwd=d,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            # Removing the last device must leave the normal all-host policy.
            defaults=code.split('for bypass in off lan; do')[0]+'''
get_acl_rule_indexes(){ :; }
bypass=off
acl_stage_family 4 || exit 8
if grep -q -- '--mac-source' 4.*.new; then exit 9; fi
grep -q -- '-j SHADOWSOCKS_SHU' 4.nat.new || exit 10
grep -q -- '-g SHADOWSOCKS_SHU' 4.mangle.new || exit 11
grep -q -- '-g SHADOWSOCKS_SHU' 4.filter.new || exit 12
grep -q -- '-j DNAT' 4.nat.new || exit 13
'''
            subprocess.run(['bash','-c',defaults],cwd=d,check=True)
            for match, source in [
                ('ip', '-s 192.0.2.1'),
                ('ip_mac', '-s 192.0.2.1 -m mac --mac-source 02:00:00:00:00:01'),
                ('mac', '-m mac --mac-source 02:00:00:00:00:01'),
            ]:
                variant=code.split('for bypass in off lan; do')[0]+f'''
ss_acl_match_1={match}
bypass=off
acl_stage_family 4 || exit 14
check nat SHADOWSOCKS tcp 0 <4.nat.new || exit 15
check nat SHADOWSOCKS_DNS_0 udp 0 <4.nat.new || exit 16
check mangle SHADOWSOCKS udp 0 <4.mangle.new || exit 17
check filter SHADOWSOCKS udp 443 <4.filter.new || exit 18
grep -q -- '{source}' 4.mangle.new || exit 19
if [ "{match}" = ip ] && grep -q -- '--mac-source' 4.*.new; then exit 20; fi
if [ "{match}" != ip ] && ! grep -q -- '{source}' 4.filter.new; then exit 21; fi
'''
                subprocess.run(['bash','-c',variant],cwd=d,check=True)

    def test_dns_hot_reload_dnsmasq_restart(self):
        core=(T/'ss/ssconfig.sh').read_text()
        runtime=func(core,'reload_dns_runtime')
        self.assertIn('if [ "${_rdns_bin}" = "smartdns" ] && [ "${_rdns_port}" = "7913" ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then', runtime)
        self.assertIn('service restart_dnsmasq >/dev/null 2>&1 || return 1', runtime)
        self.assertIn('until [ "$(pidof dnsmasq)" != "${_rdns_dm_pids}" ] && fss_named_listener udp 53 dnsmasq local4 >/dev/null; do', runtime)
        self.assertLess(runtime.index('dns_wait_daemon_ready "${_rdns_bin}" "${_rdns_port}"'), runtime.index('service restart_dnsmasq'))
        self.assertIn('elif [ "${_rdns_port}" != "53" ]; then', runtime)
        self.assertIn('kill -HUP ${_rdns_dm_pids}', runtime)
        cache=func(core,'reload_smartdns_cache')
        self.assertIn('if [ "${ss_basic_dns_serverx:-0}" = "0" ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then', cache)
        self.assertIn('service restart_dnsmasq >/dev/null 2>&1 || return 1', cache)
        self.assertIn('fss_named_listener udp 53 dnsmasq local4', cache)
        self.assertIn('kill -HUP ${dm_pids}', cache)
