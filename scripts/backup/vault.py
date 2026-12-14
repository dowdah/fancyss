"""LAN-only, single encrypted snapshot transfer. No directory listing or overwrite."""
import argparse
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import shutil
import time

class Vault(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    def allowed(self):
        return self.path == '/baseline.enc' and self.client_address[0] == options.router

    def do_PUT(self):
        if not self.allowed() or options.read_only or archive.exists():
            return self.send_error(403)
        size = int(self.headers.get('Content-Length', '0'))
        if not 1024 < size < 64 * 1024**2:
            return self.send_error(400)
        # The router verifies its locally pinned digest before decrypting.
        tmp = archive.with_suffix('.partial')
        with tmp.open('xb') as f:
            while size:
                chunk = self.rfile.read(min(size, 65536))
                if not chunk:
                    raise EOFError()
                f.write(chunk)
                size -= len(chunk)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, archive)
        tmp.unlink()
        self.send_response(201)
        self.end_headers()

    def do_GET(self):
        if self.path == '/health' and self.client_address[0] == options.router:
            import subprocess
            check=Path('scripts/verify/accept.py')
            if not check.is_file():
                return self.send_error(503)
            result=subprocess.run(['python3',str(check)],stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,timeout=5)
            if result.returncode or not result.stdout.startswith(b'fresh_lan_samples_ok '):
                return self.send_error(503)
            stamp=int(result.stdout.split()[-1])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(f'{stamp}\n'.encode())
            return
        if not self.allowed() or not archive.is_file():
            return self.send_error(404)
        with archive.open('rb') as f:
            self.send_response(200)
            self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size))
            self.end_headers()
            shutil.copyfileobj(f, self.wfile)

if __name__ == '__main__':
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument('bind')
    p.add_argument('router')
    p.add_argument('--read-only', action='store_true')
    p.add_argument('--seconds', type=int, default=7200)
    options = p.parse_args()
    archive = Path('baseline.enc')
    with HTTPServer((options.bind, 18664), Vault) as server:
        server.timeout = 2
        end = time.monotonic() + options.seconds
        while time.monotonic() < end and not Path('stop').exists():
            server.handle_request()
