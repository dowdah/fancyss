import subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OVERLAY=ROOT/'.cache/364/overlay'
def shell(cmd, **kw):
    return subprocess.run(['sh','-c',cmd],text=True,capture_output=True,**kw)
class Migration(unittest.TestCase):
    def test_hooks(self):
        full=(OVERLAY/'ss/ssconfig.sh').read_text()
        start=full.index('append_if_not_exists mangle -A SHADOWSOCKS -p udp -m set --match-set ignlist dst')
        self.assertIn('f364-vowifi apply',full[start:start+222])
        self.assertIn('f364-vowifi emit',(OVERLAY/'scripts/ss_partial_apply.sh').read_text())
        self.assertLess(full.index('AIRPORT_DNS_PREFLIGHT_FAILED'),full.index('ss_pre_stop',full.index('apply_ss() {')))
        self.assertNotIn('rm -rf /jffs/wglist',(OVERLAY/'migrate.sh').read_text())
    def test_start_sequence(self):
        text=(ROOT/'patches/airport-dns/sequence.sh').read_text()
        fixture=text+"""
ss_basic_mode=7; ss_basic_dns_plan=2; ss_basic_dns_serverx=0; shunt_hot_restart=0
wait_async_xray_test(){ echo test; }
start_xray_launch(){ echo start; }
fss_named_listener(){ [ "$2" != "$unavailable" ]; }
usleep(){ :; }
echo_date(){ echo "$1"; }
start_dns_x(){ echo dns; }
restart_dnsmasq(){ echo forward; }
f364_start_ordered ''
"""
        self.assertEqual(shell(fixture).stdout.splitlines(),
            ['test','start','F364_XRAY_READY','dns','F364_SMARTDNS_READY','forward'])
        for port in ('23456','7913'):
            r=shell('unavailable='+port+'\n'+fixture)
            self.assertNotEqual(r.returncode,0)
            self.assertNotIn('forward',r.stdout)
            if port=='23456': self.assertNotIn('dns',r.stdout)
        self.assertIn('elif [ "${ss_basic_mode}" = "7" ]', (OVERLAY/'ss/ssconfig.sh').read_text())
    def test_vowifi(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'cfg'
            script=(OVERLAY/'scripts/f364-vowifi').read_text().replace('/jffs/configs/fancyss-vowifi-bypass.conf',str(f))
            def run(args):
                return shell('''dbus(){ echo 7; }
nvram(){ echo br0; }
logger(){ :; }
iptables(){ case "$3" in -C) test -f rule;; -I) echo "$*" >rule;; -D) rm rule;; esac; }
set -- '''+args+'\n'+script,cwd=d)
            self.assertEqual(run('emit').stdout,'')
            for _ in range(2):
                self.assertEqual(run('set lan').returncode,0)
                self.assertIn('--dports 500,4500',run('emit').stdout)
            self.assertTrue((Path(d)/'rule').exists())
            self.assertNotEqual(run('set invalid').returncode,0)
            self.assertEqual(f.read_text(),'lan\n')
            self.assertEqual(run('set off').returncode,0)
            self.assertFalse((Path(d)/'rule').exists())
            self.assertEqual(run('emit').stdout,'')
            f.write_text('02:00:00:00:00:01 198.51.100.0/24')
            self.assertIn('--mac-source',run('emit').stdout)
    def test_dns_and_suffix(self):
        text=(OVERLAY/'scripts/ss_node_shunt.sh').read_text()
        def func(name):
            i=text.index(name+'() {')
            return text[i:text.index('\n}',i)+2]+'\n'
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'rules').write_text('a|DIRECT|body|builtin|custom_cm_recording_body|\nb|DIRECT|other|builtin|cn|\nc|REJECT|other|custom||\nd|3|proxy|custom||\n')
            (p/'body').write_text('domain:livefilestore.com\n')
            (p/'other').write_text('domain:unused.invalid\n')
            r=shell(func('fss_shunt_custom_domain_to_tokens')+func('fss_shunt_rebuild_proxy_domains')+'''
printf 'domain:goog\\ninvalid\\nfull:test.invalid\\n'| fss_shunt_custom_domain_to_tokens >proxy
FSS_SHUNT_RUNTIME_PROXY_FILE=result
fss_shunt_rebuild_proxy_domains rules new''',cwd=d)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(set((p/'result').read_text().splitlines()),{'goog','test.invalid','livefilestore.com'})
if __name__=='__main__':unittest.main()
