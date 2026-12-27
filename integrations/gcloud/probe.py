"""Mac-side GCloud data path checks. No VM power operations or production payloads."""

import argparse
import contextlib
import json
import os
import select
import shlex
import signal
import socket
import socketserver
import struct
import subprocess as sp
import tempfile
import threading
import time
from pathlib import Path

N = 384 * 1024
HOSTS = {
    "compute.googleapis.com",
    "tunnel.cloudproxy.app",
    "mtls.tunnel.cloudproxy.app",
}
INSPECT = Path(__file__).with_name("inspect.sh")


class Connect(socketserver.StreamRequestHandler):
    """Only CONNECT to the probe destinations. TLS stays end to end."""

    rbufsize = 0

    def handle(self):
        self.connection.settimeout(12)
        parts = self.rfile.readline(1024).split()
        if len(parts) != 3 or parts[0] != b"CONNECT":
            return
        host, _, port = parts[1].decode("ascii").partition(":")
        if host not in self.server.hosts or port != "443":
            return
        for _ in range(32):
            if self.rfile.readline(4096) == b"\r\n":
                break
        else:
            return
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(12)
            s.connect(self.server.sockpath)
            s.sendall(b"\x05\x01\x00")
            with s.makefile("rb") as reader:
                if reader.read(2) != b"\x05\x00":
                    return
                name = host.encode("ascii")
                s.sendall(
                    b"\x05\x01\x00\x03"
                    + bytes([len(name)])
                    + name
                    + struct.pack("!H", 443)
                )
                reply = reader.read(4)
                if len(reply) != 4 or reply[:2] != b"\x05\x00":
                    return
                size = {1: 4, 4: 16}.get(reply[3])
                if reply[3] == 3:
                    size = ord(reader.read(1))
                if not size or len(reader.read(size + 2)) != size + 2:
                    return
                self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                while True:
                    ready = select.select([s, self.connection], [], [], 45)[0]
                    if not ready:
                        return
                    for src in ready:
                        data = src.recv(65536)
                        if not data:
                            return
                        (s if src is self.connection else self.connection).sendall(data)


class Relay(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def handle_error(self, *args):
        # A failed CONNECT is reported by the TLS client. Never log traffic.
        pass


def stop(p):
    if p.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(3)
        except sp.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()


@contextlib.contextmanager
def via(ssh, socks, public=False):
    # A private Unix socket avoids publishing an unrestricted SOCKS listener.
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        path = d + "/s"
        cmd = ssh + [
            "-N",
            "-o",
            "ExitOnForwardFailure=yes",
            "-L",
            f"{path}:127.0.0.1:{socks}",
        ]
        p = sp.Popen(cmd, stderr=sp.DEVNULL, stdin=sp.DEVNULL, start_new_session=True)
        try:
            for _ in range(100):
                if Path(path).is_socket():
                    break
                if p.poll() is not None:
                    raise ConnectionError("router SSH")
                time.sleep(0.1)
            else:
                raise TimeoutError("router SSH")
            with Relay(("127.0.0.1", 0), Connect) as relay:
                relay.sockpath = path
                relay.hosts = HOSTS | ({"speed.cloudflare.com"} if public else set())
                threading.Thread(target=relay.serve_forever, daemon=True).start()
                try:
                    yield relay.server_address[1]
                finally:
                    relay.shutdown()
        finally:
            stop(p)


def topology(ssh):
    p = sp.run(
        ssh + ["/bin/sh", "-s"],
        input=INSPECT.read_bytes(),
        capture_output=True,
        check=True,
        timeout=15,
    )
    data = json.loads(p.stdout)
    if any(
        not isinstance(v, int) or not 1024 <= v <= 65535 for v in data["ports"].values()
    ):
        raise ValueError("invalid ports")
    return data["active"], data["ports"]


def public_test(port):
    result = {}
    for leg, url in [
        ("tls", "tunnel.cloudproxy.app/"),
        ("compute", "compute.googleapis.com/"),
        ("down", f"speed.cloudflare.com/__down?bytes={N}"),
        ("up", "speed.cloudflare.com/__up"),
    ]:
        cmd = [
            "curl",
            "-q",
            "-sS",
            "--noproxy",
            "",
            "--max-time",
            "12",
            "--proxy",
            f"http://127.0.0.1:{port}",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code} %{size_download} %{size_upload} %{time_total}",
        ]
        if leg == "up":
            cmd += [
                "-H",
                "Content-Type: application/octet-stream",
                "--data-binary",
                "@-",
            ]
        p = sp.run(
            cmd + ["https://" + url],
            check=False,
            input=os.urandom(N) if leg == "up" else b"",
            capture_output=True,
            timeout=15,
        )
        code, down, up, elapsed = p.stdout.decode().split()
        ok = not p.returncode and (
            code == "200" if leg in ("up", "down") else code in ("200", "404")
        )
        if leg in ("up", "down"):
            ok = ok and int(up if leg == "up" else down) == N
        result[leg] = round(float(elapsed), 3) if ok else None
    return result


def gcloud(cfg, op, port):
    flags = [
        "--quiet",
        "--project=" + cfg["project"],
        "--zone=" + cfg["zone"],
        "--account=" + cfg["account"],
    ]
    env = dict(
        os.environ,
        CLOUDSDK_PROXY_TYPE="http",
        CLOUDSDK_PROXY_ADDRESS="127.0.0.1",
        CLOUDSDK_PROXY_PORT=str(port),
        CLOUDSDK_CORE_DISABLE_PROMPTS="1",
    )
    if port is None:
        env = dict(os.environ, CLOUDSDK_CORE_DISABLE_PROMPTS="1")
    cmd = ["gcloud", "compute", *op, *flags]
    return cmd, env


def power(cfg, port):
    cmd, env = gcloud(
        cfg,
        ["instances", "describe", cfg["instance"], "--format=json(status,id)"],
        port,
    )
    p = sp.run(cmd, env=env, capture_output=True, timeout=22, check=True)
    vm = json.loads(p.stdout)
    return vm["status"], str(vm["id"])


def transfer(cfg, port, instance_id):
    if not instance_id.isdecimal():
        raise ValueError("invalid instance")
    proxy, env = gcloud(
        cfg,
        [
            "start-iap-tunnel",
            cfg["instance"],
            "22",
            "--listen-on-stdin",
            "--verbosity=warning",
        ],
        port,
    )
    alias = "compute." + instance_id
    cmd = [
        "ssh",
        "-F",
        "/dev/null",
        "-T",
        "-i",
        str(Path.home() / ".ssh/google_compute_engine"),
        "-o",
        "UserKnownHostsFile=" + str(Path.home() / ".ssh/google_compute_known_hosts"),
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "Compression=no",
        "-o",
        "ConnectTimeout=18",
        "-o",
        "ProxyCommand=" + shlex.join(proxy),
        cfg["ssh_user"] + "@" + alias,
        "printf 'READY\\n'; cat",
    ]
    payload = os.urandom(N)
    p = sp.Popen(
        cmd,
        env=env,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        start_new_session=True,
    )
    try:
        if (
            not select.select([p.stdout], [], [], 23)[0]
            or p.stdout.readline(6) != b"READY\n"
        ):
            return "connect", None
        start = time.monotonic()
        out, _ = p.communicate(payload, timeout=15)
        elapsed = round(time.monotonic() - start, 3)
        return (
            "ok"
            if p.returncode == 0 and out == payload and elapsed <= 10
            else "transfer"
        ), elapsed
    except sp.TimeoutExpired:
        return "timeout", None
    finally:
        stop(p)
        p.stdin.close()
        p.stdout.close()


def probe(ssh, socks, cfg):
    try:
        with via(ssh, socks) as port:
            try:
                status, vm_id = power(cfg, port)
            except (sp.SubprocessError, ValueError):
                return "control", None
            if status != "RUNNING":
                return "off", None
            return transfer(cfg, port, vm_id)
    except (OSError, sp.SubprocessError):
        return "local", None


def ssh_args(args):
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ConnectTimeout=6",
        "-o",
        "LogLevel=ERROR",
        "-p",
        str(args.port),
        args.router,
    ]


def inspect(args):
    ssh = ssh_args(args)
    node, ports = topology(ssh)
    if not args.all:
        if node not in ports:
            raise ValueError("active outbound has no diagnostic SOCKS port")
        ports = {node: ports[node]}
    if args.action == "public":
        report = {}
        for n, socks in ports.items():
            with via(ssh, socks, True) as port:
                report[n] = public_test(port)
        return {"active": node, "tests": report}
    cfg = json.loads((args.studio / "config.json").read_text())
    if args.action == "check":
        return {
            "active": node,
            "tests": {n: probe(ssh, p, cfg) for n, p in ports.items()},
        }


def options(actions):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=actions)
    parser.add_argument("--router", required=True)
    parser.add_argument("--port", type=int, default=2333)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument(
        "--all", action="store_true", help="also test other loaded SOCKS endpoints"
    )
    args = parser.parse_args()
    return args


if __name__ == "__main__":
    print(json.dumps(inspect(options(["public", "check"]))))
