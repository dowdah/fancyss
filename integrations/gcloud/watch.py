"""Supplemental home-only observation. The router never depends on this process."""

import json
import os
import subprocess as sp
import time
from pathlib import Path

import probe


def home(args):
    route = sp.run(
        ["/sbin/route", "-n", "get", "default"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    return ("gateway: " + args.router.split("@")[-1]) in (
        line.strip() for line in route.stdout.splitlines()
    )


def local_tun():
    route = sp.run(
        ["/sbin/route", "-n", "get", "tunnel.cloudproxy.app"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    return any(
        line.strip().startswith("interface: utun")
        for line in route.stdout.splitlines()
    )


def check(args, state):
    runtime = args.studio / ".g4-runtime"
    if not home(args):
        return "away"
    if local_tun():
        return "local_tun"
    if (runtime / "mode").read_text().strip() not in ("llm", "image"):
        return "sleep"
    # Strict SSH host verification also protects against duplicate LAN subnets.
    node, _ = probe.topology(probe.ssh_args(args))
    if state.get("active") not in (None, node):
        (runtime / "gcloud-route").touch()
        state["tested"] = 0
    state["active"] = node
    now = time.time()
    if now - state.get("tested", 0) < 590:
        return "idle"
    cfg = json.loads((args.studio / "config.json").read_text())
    state["tested"] = int(now)
    status, vm_id = probe.power(cfg, None)
    if status != "RUNNING":
        return "off"
    result, seconds = probe.transfer(cfg, None, vm_id)
    state["transfer"] = [result, seconds]
    return result


def error_detail(exc):
    if isinstance(exc, sp.CalledProcessError):
        err = (
            exc.stderr.decode("utf-8", "replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        first = next((line.strip() for line in err.splitlines() if line.strip()), "")
        return (first or f"returncode={exc.returncode}")[:120]
    return str(exc).strip()[:120]


def main():
    args = probe.options(["watch"])
    os.umask(0o077)
    file = Path(__file__).with_name("status.json")
    state = json.loads(file.read_text()) if file.exists() else {}
    state.pop("detail", None)
    try:
        state["result"] = check(args, state)
    except (OSError, sp.SubprocessError, ValueError, KeyError) as exc:
        state["result"] = type(exc).__name__
        detail = error_detail(exc)
        if detail:
            state["detail"] = detail
    state["checked"] = int(time.time())
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state) + "\n")
    tmp.replace(file)


if __name__ == "__main__":
    main()
