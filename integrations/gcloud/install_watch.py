"""Install just the read-only Mac observer. No router policy or credentials copied."""

import os
import plistlib
import shutil
import subprocess as sp
from pathlib import Path

import probe


def main():
    args = probe.options(["watch"])
    label = "com.local.gcloud-iap-check"
    base = Path.home() / ".local/share/fss-gcloud"
    plist = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    if base.exists() or plist.exists():
        raise SystemExit("Observer already present")
    os.umask(0o077)
    base.mkdir(parents=True)
    for f in ("probe.py", "inspect.sh", "watch.py"):
        shutil.copyfile(Path(__file__).with_name(f), base / f)
    cfg = {
        "Label": label,
        "ProgramArguments": [
            shutil.which("python3"),
            "-B",
            str(base / "watch.py"),
            "watch",
            "--router",
            args.router,
            "--port",
            str(args.port),
            "--studio",
            str(args.studio.resolve()),
        ],
        "RunAtLoad": True,
        "StartInterval": 120,
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        },
    }
    plist.write_bytes(plistlib.dumps(cfg))
    sp.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], check=True)


if __name__ == "__main__":
    main()
