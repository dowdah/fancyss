"""Print the exact installer-owned rollback scope for the pinned official tarball."""
from pathlib import Path
import re,sys
root=Path(sys.argv[1])
installer=(root/'install.sh').read_text()
paths={'ss','configs/fancyss','scripts/uninstall_shadowsocks.sh','scripts/ss_install.sh',
       'scripts/ss_runtime_nodes.sh','scripts/f364-vowifi','res/layer/layer.js',
       'init.d/S99shadowsocks.sh','init.d/N99shadowsocks.sh','bin/rss-tunnel',
       'bin/fss-anytls-client','bin/fss-anytls-webtest-client'}
for folder in ('scripts','bin','res','webs'):
    paths.update(str(f.relative_to(root)) for f in (root/folder).iterdir() if f.is_file())
paths.update(re.findall(r'rm -rf /koolshare/((?:bin|res)/[\w.-]+)(?=\s)',installer))
paths.update(['res/ss-admin.js','res/ss-xdrive.js'])
print(*sorted('jffs/.koolshare/'+p for p in paths),sep='\n')
names=re.search(r'FSS_DATA_OFFLOAD_BINS="([^"]+)"',installer)[1].split()
names+=re.search(r'FSS_DATA_CLEANUP_BINS="\$\{FSS_DATA_OFFLOAD_BINS\} ([^"]+)"',installer)[1].split()
print(*sorted('data/'+n for n in names),sep='\n')
print('jffs/configs/fancyss-vowifi-bypass.conf\njffs/configs/airport-smartdns.conf\njffs/configs/dnsmasq.d/airport-node-forward.conf\njffs/bin/airdns')
