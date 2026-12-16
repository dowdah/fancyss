"""Verify the release and build the rollback scope without touching production."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import re
import tarfile
import tempfile

root = Path(__file__).resolve().parents[2]
stage = root / '.cache/368'
lock = json.loads((root / 'upstream.lock.json').read_text())
package = stage / Path(lock['package']).name
official = stage / 'official/shadowsocks'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def extract():
    check(lock['version'] == '3.6.8' and digest(package) == lock['sha256'], 'Wrong release')
    with tempfile.TemporaryDirectory(dir=stage) as tmp, tarfile.open(package) as tf:
        names = set()
        for m in tf:
            p = PurePosixPath(m.name)
            check((m.isdir() or m.isfile()) and p.parts[0] == 'shadowsocks' and
                  '..' not in p.parts and p not in names, 'Bad archive entry')
            names.add(p)
        tf.extractall(tmp, filter='data')
        clean = Path(tmp) / 'shadowsocks'
        if not official.exists():
            official.parent.mkdir(exist_ok=True)
            clean.rename(official)
        else:
            def tree(d):
                files = {}
                for f in d.rglob('*'):
                    check(not f.is_symlink(), 'Unexpected symlink')
                    if f.is_file():
                        files[f.relative_to(d)] = digest(f)
                return files
            check(tree(clean) == tree(official), 'Unexpected extracted contents')
    check((official/'.valid').read_text().strip() == 'hnd', 'Wrong architecture')
    check((official/'ss/version').read_text().strip() == '3.6.8', 'Wrong version')
    targets = {'ss','configs/fancyss','scripts/ss_runtime_nodes.sh','scripts/f364-vowifi',
               'init.d/N99shadowsocks.sh','init.d/S99shadowsocks.sh'}
    inputs, destinations = set(), set()
    for line in (official/'.size_manifest').read_text().splitlines():
        if line.startswith('#'):
            continue
        rel, dst, n, md5, *_ = line.split('\t')
        for path, seen in [(rel, inputs), (dst, destinations)]:
            check(re.fullmatch(r'[a-zA-Z0-9_./-]+', path) and not path.startswith('/') and
                  '..' not in PurePosixPath(path).parts and str(PurePosixPath(path)) == path and
                  path not in seen, 'Invalid or duplicate manifest path')
            seen.add(path)
        check(dst.split('/')[0] in {'bin','scripts','webs','ss','res'}, dst)
        data = (official/rel).read_bytes()
        check(len(data) == int(n) and hashlib.md5(data).hexdigest() == md5, rel)
        if not dst.startswith('ss/'):
            targets.add(dst)
    paths = {'jffs/.koolshare/'+p for p in targets}
    bins = re.search(r'FSS_DATA_OFFLOAD_BINS="([^"]+)"', (official/'install.sh').read_text())[1]
    paths.update('data/'+n for n in bins.split())
    paths.update(['jffs/configs/fancyss-vowifi-bypass.conf','jffs/configs/airport-smartdns.conf',
                  'jffs/configs/dnsmasq.d/airport-node-forward.conf','jffs/bin/airdns'])
    (stage/'targets').write_text(''.join(path+'\n' for path in sorted(paths)))


if __name__ == '__main__':
    extract()
