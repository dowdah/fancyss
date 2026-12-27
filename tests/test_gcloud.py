import base64
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "integrations" / "gcloud"
sys.path.insert(0, str(ROOT))

import probe
import watch


class GCloudTest(unittest.TestCase):
    def _router_functions(self):
        code = (ROOT / "router.sh").read_text()
        return code[code.index("preset_id=") : code.index("apply(){")]

    def _run_router_jq(self, func, data, *args):
        p = subprocess.run(
            ["bash", "-c", self._router_functions() + f'\n{func} "$@"', "test", *args],
            input=json.dumps(data),
            check=False,
            capture_output=True,
            text=True,
        )
        if p.returncode:
            raise ValueError(p.stderr or f"rc={p.returncode}")
        return json.loads(base64.b64decode(p.stdout))

    def test_preset_and_rule_roundtrip_migrate_and_webui_save(self):
        domains = (
            "full:tunnel.cloudproxy.app\n"
            "full:mtls.tunnel.cloudproxy.app\n"
            "full:compute.googleapis.com\n"
            "full:iap.googleapis.com\n"
        )
        body = base64.b64encode(domains.encode()).decode()
        presets = [
            {
                "id": "custom_google_ai",
                "label": "Google",
                "policy": "proxy",
                "description": "Google",
                "domain_b64": base64.b64encode(b"domain:google.com\n").decode(),
                "ip_b64": "",
            }
        ]
        rules = [
            {"id": "cm_recording_body", "source": "builtin", "enabled": "1", "preset": "custom_cm_recording_body", "target_node_id": "DIRECT"},
            {"id": "google_ai", "source": "builtin", "enabled": "1", "preset": "custom_google_ai", "target_node_id": "13"},
            {"id": "docker_hub_pull", "source": "builtin", "enabled": "1", "preset": "custom_docker_hub_pull", "target_node_id": "9"},
        ]

        # Install native custom preset + rule.
        up_presets = self._run_router_jq("edit_presets", presets, "upsert")
        self.assertEqual(len(up_presets), 2)
        self.assertEqual(up_presets[0]["id"], "custom_google_ai")
        self.assertEqual(up_presets[1]["id"], "custom_gcloud_iap")
        self.assertEqual(up_presets[1]["domain_b64"], body)
        self.assertEqual(up_presets[1]["policy"], "proxy")

        installed = self._run_router_jq("edit", rules, "10", "new", "id_10")
        self.assertEqual(installed[1]["id"], "gcloud_iap")
        self.assertEqual(installed[1]["source"], "builtin")
        self.assertEqual(installed[1]["preset"], "custom_gcloud_iap")
        self.assertEqual(installed[1]["custom_b64"], "")
        self.assertEqual(installed[1]["target_node_id"], "10")
        self.assertEqual(installed[1]["target_node_identity"], "id_10")

        # Duplicate install rejected.
        with self.assertRaises(ValueError):
            self._run_router_jq("edit", installed, "10", "new", "id_10")

        # Switch updates node id and identity while preserving other rules.
        switched = self._run_router_jq("edit", installed, "8", "10", "id_8")
        self.assertEqual(switched[1]["target_node_id"], "8")
        self.assertEqual(switched[1]["target_node_identity"], "id_8")
        self.assertEqual(switched[0], rules[0])
        self.assertEqual(switched[2], rules[1])
        self.assertEqual(switched[3], rules[2])

        # Legacy inline custom rule migration preserves ai_preserved and other rules.
        legacy_rules = [
            rules[0],
            {
                "id": "gcloud_iap",
                "source": "custom",
                "enabled": "1",
                "preset": "",
                "remark": "GCloud IAP",
                "custom_b64": body,
                "target_node_id": "11",
                "target_node_identity": "",
            },
            {"id": "ai_preserved", "source": "builtin", "enabled": "1", "preset": "ai", "remark": "AI", "target_node_id": "10"},
            rules[1],
            rules[2],
        ]
        migrated = self._run_router_jq("edit", legacy_rules, "", "migrate", "id_11")
        self.assertEqual(migrated[1]["source"], "builtin")
        self.assertEqual(migrated[1]["preset"], "custom_gcloud_iap")
        self.assertEqual(migrated[1]["custom_b64"], "")
        self.assertEqual(migrated[1]["target_node_id"], "11")
        self.assertEqual(migrated[1]["target_node_identity"], "id_11")
        self.assertEqual(migrated[2]["id"], "ai_preserved")
        self.assertEqual(migrated[2]["target_node_id"], "10")

        # Simulate Module_shadowsocks.asp save_shunt_rule_editor_state:
        # preset exists in shuntPresetMap, so saving keeps preset="custom_gcloud_iap" and domains intact.
        preset_map = {p["id"]: p for p in up_presets}
        edited = dict(migrated[1])
        selected_source = edited["preset"] or "ai"
        self.assertIn(selected_source, preset_map)
        edited["source"] = "builtin"
        edited["preset"] = selected_source
        edited["custom_b64"] = ""
        edited["remark"] = preset_map[selected_source]["label"]
        self.assertEqual(edited["preset"], "custom_gcloud_iap")
        self.assertEqual(
            base64.b64decode(preset_map[edited["preset"]]["domain_b64"]).decode(),
            domains,
        )

        # Removal strips only gcloud_iap and custom_gcloud_iap.
        self.assertEqual(self._run_router_jq("edit", switched, "remove", "8", ""), rules)
        self.assertEqual(self._run_router_jq("edit_presets", up_presets, "remove"), presets)

        # Reject corrupted rule.
        bad = [dict(r) for r in switched]
        bad[1]["preset"] = "ai"
        with self.assertRaises(ValueError):
            self._run_router_jq("edit", bad, "10", "8", "id_10")

    def test_off_never_starts_or_tunnels(self):
        with (
            patch.object(probe, "via", return_value=contextlib.nullcontext(123)),
            patch.object(probe, "power", return_value=("TERMINATED", "1")),
            patch.object(probe, "transfer") as tx,
        ):
            self.assertEqual(probe.probe([], 321, {}), ("off", None))
            tx.assert_not_called()

    def test_transfer_verifies_payload(self):
        cfg = {
            "instance": "fixture",
            "ssh_user": "fixture",
            "project": "demo",
            "account": "example",
            "zone": "test",
        }
        spawn = subprocess.Popen
        for cmd, result in [("cat", "ok"), ("cat >/dev/null; echo wrong", "transfer")]:

            def fake(*args, cmd=cmd, **kwargs):
                return spawn(["sh", "-c", "echo READY; " + cmd], **kwargs)

            with patch.object(probe.sp, "Popen", side_effect=fake):
                self.assertEqual(probe.transfer(cfg, 123, "42")[0], result)


class QualityAndCandidateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("quality.sh", "candidate.sh"):
            text = (ROOT / name).read_text()
            text = text.replace("export PATH=", f"export PATH={self.root}:")
            if name == "candidate.sh":
                text = text.replace("/proc/meminfo", str(self.root / "meminfo"))
                text = text.replace("/koolshare/ss/xray.json", str(self.root / "xray.json"))
                text = text.replace("/tmp/anytls_shunt.json", str(self.root / "anytls_shunt.json"))
                text = text.replace("/tmp/webtest.lock", str(self.root / "webtest.lock"))
                text = text.replace("/var/run/fancyss-shunt-hot/pending", str(self.root / "pending"))
                text = text.replace("/tmp/gc-probe.$$", str(self.root / "probe.$$"))
                text = text.replace("/koolshare/bin/anytls-zig", str(self.root / "anytls-zig"))
                text = text.replace('"/proc/$pid/status"', f'"{self.root}/status"')
            p = self.root / name
            p.write_text(text)
            p.chmod(0o700)

    def _mock_curl(self, body):
        f = self.root / "curl-fancyss"
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(0o700)

    def test_quality_exit_codes_and_google_range_validation(self):
        # All 6 pass -> rc 0.
        self._mock_curl(
            """case "$*" in
              *googlechrome*) echo "206 0 393216 0.8 0.3" ;;
              *__up*) cat >/dev/null; echo "200 393216 0 0.9 0.8" ;;
              *) echo "404 0 1561 0.4 0.3" ;;
            esac"""
        )
        p = subprocess.run(["bash", self.root / "quality.sh", "19244"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for leg in ("iap1", "iap2", "mtls", "compute", "gdown", "up"):
            self.assertIn(f"{leg} ", p.stdout)

        # Only Cloudflare upload fails -> rc 3 (soft degraded).
        self._mock_curl(
            """case "$*" in
              *googlechrome*) echo "206 0 393216 0.8 0.3" ;;
              *__up*) cat >/dev/null; exit 28 ;;
              *) echo "404 0 1561 0.4 0.3" ;;
            esac"""
        )
        p = subprocess.run(["bash", self.root / "quality.sh", "19244"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("up failed timeout", p.stdout)

        # gdown returning 200 instead of 206 or short bytes -> rc 1.
        self._mock_curl(
            """case "$*" in
              *googlechrome*) echo "206 0 1000 0.8 0.3" ;;
              *) echo "404 0 1561 0.4 0.3" ;;
            esac"""
        )
        p = subprocess.run(["bash", self.root / "quality.sh", "19244"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("gdown failed short_206", p.stdout)

        # Google endpoint TLS EOF -> rc 1 with tls_eof classification.
        self._mock_curl(
            """case "$*" in
              *mtls*) exit 35 ;;
              *) echo "404 0 1561 0.4 0.3" ;;
            esac"""
        )
        p = subprocess.run(["bash", self.root / "quality.sh", "19244"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("mtls failed tls_eof", p.stdout)

    def test_candidate_loaded_24m_vs_unloaded_48m_threshold(self):
        self._mock_curl(
            """case "$*" in
              *googlechrome*) echo "206 0 393216 0.8 0.3" ;;
              *__up*) cat >/dev/null; echo "200 393216 0 0.9 0.8" ;;
              *) echo "404 0 1561 0.4 0.3" ;;
            esac"""
        )
        node_tool = self.root / "node-tool"
        node_tool.write_text(
            """#!/bin/sh
            out=""
            id=""
            while [ $# -gt 0 ]; do
              case "$1" in
                --output-dir) out="$2"; shift 2 ;;
                --ids) id="$2"; shift 2 ;;
                *) shift ;;
              esac
            done
            mkdir -p "$out/nodes"
            printf '{"tag":"proxy%s","protocol":"socks"}\\n' "$id" > "$out/nodes/${id}_outbounds.json"
            printf '{"listen":"127.0.0.1:0","server":"fixture"}\\n' > "$out/nodes/${id}_anytls_endpoint.json"
            """
        )
        node_tool.chmod(0o700)
        (self.root / "xray.json").write_text(
            json.dumps(
                {
                    "outbounds": [
                        {
                            "tag": "proxy11",
                            "protocol": "socks",
                            "settings": {"servers": [{"address": "127.0.0.1", "port": 19244}]},
                        }
                    ]
                }
            )
        )
        (self.root / "anytls_shunt.json").write_text(
            json.dumps({"endpoints": [{"listen": "127.0.0.1:19244", "server": "fixture"}]})
        )
        (self.root / "anytls-zig").write_text("#!/bin/sh\nsleep 5\n")
        (self.root / "anytls-zig").chmod(0o700)
        (self.root / "status").write_text("VmRSS:\t512 kB\n")
        # 30 MiB available: loaded node 11 passes (>=24 MiB), unloaded node 8 skips (>=48 MiB required).
        (self.root / "meminfo").write_text("MemAvailable:   30720 kB\n")
        p_loaded = subprocess.run(["bash", self.root / "candidate.sh", "11"], capture_output=True, text=True)
        self.assertEqual(p_loaded.returncode, 0, p_loaded.stdout + p_loaded.stderr)
        p_unloaded = subprocess.run(["bash", self.root / "candidate.sh", "8"], capture_output=True, text=True)
        self.assertEqual(p_unloaded.returncode, 2, p_unloaded.stdout + p_unloaded.stderr)


class RouterPolicy(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.state = self.path / "state"
        self.state.mkdir()
        text = (ROOT / "monitor.sh").read_text()
        text = text.replace("export PATH=", "export PATH=" + str(self.path) + ":")
        text = text.replace("cut -d. -f1 /proc/uptime", "echo ${FAKE_NOW:-6000}")
        text = text.replace("/koolshare/ss/xray.json", str(self.path / "config"))
        (self.path / "monitor.sh").write_text(text)
        (self.path / "config").write_text('{"outbounds":[{"tag":"proxy10"},{"tag":"proxy3"}]}')
        for name, body in {
            "dbus": "echo ${FAKE_IDS:-10,3,17,99}",
            "flock": "exit 0",
            "router.sh": """case "$1" in
              status) echo 10;;
              stamp) echo stamp;;
              switch) echo "$2 $3 $4" >> "$GC_STATE/writes";;
            esac""",
            "candidate.sh": """echo "$1" >> "$GC_STATE/tried"
              if [ -n "${CAND_SCRIPT:-}" ]; then
                eval "$CAND_SCRIPT"
                exit $?
              fi
              if [ "$1" = 10 ]; then
                if [ -e "$GC_STATE/recovered" ] && [ "$(grep -c '^10$' "$GC_STATE/tried")" -ge 3 ]; then :
                else exit "${FAIL:-1}"; fi
              fi
              [ "$1" = 99 ] && exit 1
              echo iap1 404 0.3 0.3; echo iap2 404 0.3 0.3; echo mtls 404 0.3 0.3
              echo compute 404 0.5 0.4; echo gdown 206 1.0 0.4
              if [ "$1" = 3 ]; then echo up 200 6.0 5.0; else echo up 200 1.0 0.9; fi""",
        }.items():
            file = self.path / name
            file.write_text("#!/bin/sh\n" + body + "\n")
            file.chmod(0o700)

    def tick(self, action="auto", failure=1, extra_env=None):
        env = dict(os.environ, GC_STATE=str(self.state), FAIL=str(failure))
        if extra_env:
            env.update(extra_env)
        subprocess.run(["bash", self.path / "monitor.sh", action], env=env, check=True)
        file = self.state / "writes"
        return file.read_text().strip() if file.exists() else ""

    def test_only_switch_after_confirmation_and_skip_slow_node(self):
        self.assertFalse(self.tick())
        self.assertEqual(self.tick(), "10 17 stamp")
        self.assertEqual(
            (self.state / "tried").read_text().split(),
            ["10", "10", "3", "17", "17", "10"],
        )
        self.assertEqual((self.state / "until.10").read_text().strip(), "7800")

    def test_resource_errors_preserve_failure_and_slow_streaks(self):
        self.tick()
        self.assertEqual((self.state / "failures").read_text().strip(), "1")
        self.assertFalse(self.tick(failure=2))
        # Must NOT reset failures to 0.
        self.assertEqual((self.state / "failures").read_text().strip(), "1")
        self.assertEqual(self.tick(), "10 17 stamp")

    def test_soft_slow_upgrade_requires_3_rounds_and_35pct_gain(self):
        slow_cand = """
          if [ "$1" = 10 ]; then
            echo iap1 404 0.8 0.7; echo iap2 404 0.9 0.8; echo mtls 404 0.8 0.7
            echo compute 404 0.6 0.5; echo gdown 206 5.0 0.8; echo up 200 4.5 4.0
            exit 0
          fi
          if [ "$1" = 3 ]; then
            echo iap1 404 0.7 0.6; echo iap2 404 0.7 0.6; echo mtls 404 0.7 0.6
            echo compute 404 0.5 0.4; echo gdown 206 3.5 0.5; echo up 200 3.5 3.0
            exit 0
          fi
          echo iap1 404 0.3 0.3; echo iap2 404 0.3 0.3; echo mtls 404 0.3 0.3
          echo compute 404 0.3 0.3; echo gdown 206 0.9 0.3; echo up 200 0.9 0.8
          exit 0
        """
        (self.path / "policy.conf").write_text('PREFER_IDS="17"\n')
        self.assertFalse(self.tick(extra_env={"CAND_SCRIPT": slow_cand, "FAKE_NOW": "6000"}))
        self.assertEqual((self.state / "slow_streak").read_text().strip(), "1")
        self.assertFalse(self.tick(extra_env={"CAND_SCRIPT": slow_cand, "FAKE_NOW": "6600"}))
        self.assertEqual((self.state / "slow_streak").read_text().strip(), "2")
        self.assertEqual(self.tick(extra_env={"CAND_SCRIPT": slow_cand, "FAKE_NOW": "7200"}), "10 17 stamp")
        self.assertIn("degraded_switch 10 17", (self.state / "history").read_text())
        # Short cooldown (600s) for soft upgrade instead of 1800s quarantine.
        self.assertEqual((self.state / "until.10").read_text().strip(), "7800")

    def test_soft_slow_marginal_candidate_is_skipped(self):
        marginal_cand = """
          if [ "$1" = 10 ]; then
            echo iap1 404 0.8 0.7; echo iap2 404 0.8 0.7; echo mtls 404 0.8 0.7
            echo compute 404 0.6 0.5; echo gdown 206 4.2 0.8; echo up 200 3.8 3.5
            exit 0
          fi
          echo iap1 404 0.8 0.7; echo iap2 404 0.8 0.7; echo mtls 404 0.8 0.7
          echo compute 404 0.6 0.5; echo gdown 206 2.8 0.8; echo up 200 2.6 2.3
          exit 0
        """
        (self.state / "slow_streak").write_text("2\n")
        (self.state / "active").write_text("10\n")
        (self.state / "last_check").write_text("5800\n")
        self.assertFalse(self.tick(extra_env={"CAND_SCRIPT": marginal_cand, "FAKE_NOW": "6000"}))
        self.assertIn("skip_marginal", (self.state / "history").read_text())
        self.assertFalse((self.state / "until.17").exists())

    def test_exponential_backoff_skips_dead_nodes_in_rotate(self):
        # Prime dead node 3 with 2 failures -> backoff 7200s.
        (self.state / "active").write_text("10\n")
        (self.state / "last_check").write_text("5800\n")
        (self.state / "fail_streak.3").write_text("2\n")
        (self.state / "backoff.3").write_text("13200\n")
        (self.state / "cursor").write_text("1\n")
        ok_cand = """
          echo iap1 404 0.3 0.3; echo iap2 404 0.3 0.3; echo mtls 404 0.3 0.3
          echo compute 404 0.3 0.3; echo gdown 206 0.8 0.3; echo up 200 0.8 0.7
          exit 0
        """
        self.tick(extra_env={"CAND_SCRIPT": ok_cand, "FAKE_NOW": "6000"})
        # Cursor started at 1 (node 10); node 3 is backed off so rotate skips straight to node 17.
        self.assertEqual((self.state / "tried").read_text().split(), ["10", "17"])

    def test_observe_never_writes(self):
        self.tick("observe")
        self.assertFalse(self.tick("observe"))
        self.assertIn("recommend failover 10 17", (self.state / "history").read_text())

    def test_recheck_can_cancel(self):
        (self.state / "recovered").touch()
        self.tick()
        self.assertFalse(self.tick())

    def test_cooldown_and_bad_candidates(self):
        (self.state / "until.17").write_text("6700")
        self.tick()
        self.assertFalse(self.tick())
        self.assertIn("no_healthy_alternate 10 failover", (self.state / "history").read_text())

    def test_five_passes_after_cooldown(self):
        (self.state / "until.17").write_text("5000")
        self.tick()
        self.assertEqual(self.tick(), "10 17 stamp")
        self.assertEqual((self.state / "tried").read_text().split().count("17"), 5)

    def test_hold_prevents_switch_and_bulk_checks_even_on_failure(self):
        (self.state / "hold").touch()
        (self.path / "config").write_text(
            json.dumps(
                {
                    "outbounds": [
                        {
                            "tag": "proxy10",
                            "protocol": "socks",
                            "settings": {"servers": [{"address": "127.0.0.1", "port": 24510}]},
                        }
                    ]
                }
            )
        )
        curl = self.path / "curl-fancyss"
        curl.write_text('#!/bin/sh\necho "$@" >> "$GC_STATE/heads"\nexit 1\n')
        curl.chmod(0o700)
        for _ in range(3):
            self.assertFalse(self.tick())
        self.assertEqual((self.state / "heads").read_text().count("-sI"), 3)
        self.assertFalse((self.state / "tried").exists())
        self.assertEqual((self.state / "failures").read_text().strip(), "0")
        (self.state / "hold").unlink()
        self.assertFalse(self.tick())
        self.assertEqual(self.tick(), "10 17 stamp")


class AnyTlsGuardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        self.proc = self.root / "proc"
        self.proc.mkdir()
        self.conf = self.root / "anytls_shunt.json"
        self.conf.write_text(json.dumps({"endpoints": [{"listen": "127.0.0.1:19243"}]}))
        self.pid_file = self.root / "anytls_shunt.pid"
        self.md5_file = self.root / "anytls_shunt.md5"
        self.guard = self.root / "anytls_guard.sh"
        text = (ROOT / "anytls_guard.sh").read_text()
        text = text.replace("export PATH=", f"export PATH={self.bin}:")
        text = text.replace("kill -", f"{self.bin}/kill -")
        self.guard.write_text(text)
        self.guard.chmod(0o700)
        (self.proc / "uptime").write_text("5000.00 100.00\n")
        (self.proc / "meminfo").write_text("MemAvailable:   102400 kB\n")
        for name, body in {
            "dbus": '[ "$2" = ss_basic_enable ] && echo 1 || echo 7',
            "flock": "exit 0",
            "logger": "exit 0",
            "netstat": 'printf "tcp 0 0 127.0.0.1:19243 0.0.0.0:* LISTEN 99/anytls-zig\\n"',
            "pidof": '[ "$1" = xray ] && echo 1234 || cat "' + str(self.root / "pids") + '" 2>/dev/null || true',
            "date": 'if [ "$1" = "+%H" ]; then echo "${FAKE_HOUR:-12}"; else /bin/date "$@"; fi',
            "kill": 'if [ "$1" = "-0" ]; then test -e "' + str(self.root / "alive") + '"; else echo "$*" >> "' + str(self.root / "kills") + '"; rm -f "' + str(self.root / "alive") + '"; fi',
            "usleep": "exit 0",
        }.items():
            f = self.bin / name
            f.write_text("#!/bin/sh\n" + body + "\n")
            f.chmod(0o700)

    def _set_proc(self, pid, rss_kb, threads=4):
        pdir = self.proc / str(pid)
        pdir.mkdir(exist_ok=True)
        (pdir / "cmdline").write_bytes(f"/koolshare/bin/anytls-zig\0-c\0{self.conf}\0".encode())
        (pdir / "status").write_text(f"VmRSS:\t{rss_kb} kB\nThreads:\t{threads}\n")
        (self.root / "alive").touch()
        (self.root / "pids").write_text(f"{pid}\n")
        self.pid_file.write_text(f"{pid}\n")

    def _run_guard(self, action="check", extra_env=None):
        sidecar_cmd = (
            f'echo started >> "{self.root / "starts"}"; '
            f'mkdir -p "{self.proc / "200"}"; '
            f'printf "/koolshare/bin/anytls-zig\\0-c\\0{self.conf}\\0" > "{self.proc / "200/cmdline"}"; '
            f'printf "VmRSS:\\t4096 kB\\nThreads:\\t2\\n" > "{self.proc / "200/status"}"; '
            f'echo 200 > "{self.pid_file}"; echo 200 > "{self.root / "pids"}"; touch "{self.root / "alive"}"'
        )
        env = dict(
            os.environ,
            GC_STATE=str(self.state),
            GC_PERSIST_LOG=str(self.root / "events.log"),
            GC_LOCK=str(self.root / "fancyss.lock"),
            GC_ANYTLS_CONF=str(self.conf),
            GC_ANYTLS_PID=str(self.pid_file),
            GC_ANYTLS_MD5=str(self.md5_file),
            GC_PENDING_FILE=str(self.root / "pending"),
            GC_WEBTEST_LOCK=str(self.root / "webtest.lock"),
            GC_PROC_ROOT=str(self.proc),
            GC_SIDECAR_CMD=sidecar_cmd,
        )
        if extra_env:
            env.update(extra_env)
        return subprocess.run(["bash", self.guard, action], env=env, capture_output=True, text=True)

    def test_dead_process_respawns_even_under_hold(self):
        (self.state / "hold").touch()
        self.md5_file.write_text("stale")
        r = self._run_guard()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("anytls_respawned pid=200", (self.state / "history").read_text())

    def test_hold_suppresses_proactive_recycle(self):
        self._set_proc(100, 120000)
        (self.state / "hold").touch()
        r = self._run_guard()
        self.assertEqual(r.returncode, 0)
        self.assertFalse((self.root / "starts").exists())

    def test_hard_rss_recycles_and_enforces_cooldown(self):
        self._set_proc(100, 100000)
        r = self._run_guard(extra_env={"FAKE_HOUR": "14"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("anytls_recycled reason=hard_rss old_rss=100000kB new_rss=4096kB", (self.state / "history").read_text())
        # Second call inside cooldown does not recycle again even if RSS spikes.
        self._set_proc(200, 100000)
        r2 = self._run_guard(extra_env={"FAKE_HOUR": "14"})
        self.assertEqual(r2.returncode, 0)
        self.assertEqual((self.root / "starts").read_text().split(), ["started"])

    def test_quiet_hour_soft_rss_recycles_only_in_quiet_window(self):
        self._set_proc(100, 70000)
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "15"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "04"}).returncode, 0)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("reason=quiet_rss", (self.state / "history").read_text())


class HomeObserver(unittest.TestCase):
    def test_away_never_contacts_router_or_google(self):
        with (
            patch.object(watch, "home", return_value=False),
            patch.object(probe, "topology") as router,
            patch.object(probe, "power") as power,
        ):
            self.assertEqual(watch.check(SimpleNamespace(studio=Path(".")), {}), "away")
            router.assert_not_called()
            power.assert_not_called()

    def test_local_tun_skips_router_and_google(self):
        with (
            patch.object(watch, "home", return_value=True),
            patch.object(watch, "local_tun", return_value=True),
            patch.object(probe, "topology") as router,
            patch.object(probe, "power") as power,
        ):
            self.assertEqual(watch.check(SimpleNamespace(studio=Path(".")), {}), "local_tun")
            router.assert_not_called()
            power.assert_not_called()

    def test_new_route_signals_but_powered_off_never_transfers(self):
        with tempfile.TemporaryDirectory() as root:
            runtime = Path(root) / ".g4-runtime"
            runtime.mkdir()
            (runtime / "mode").write_text("image")
            (Path(root) / "config.json").write_text("{}")
            args = SimpleNamespace(studio=Path(root), port=22, router="sample")
            with (
                patch.object(watch, "home", return_value=True),
                patch.object(watch, "local_tun", return_value=False),
                patch.object(probe, "topology", return_value=("proxy17", {})),
                patch.object(probe, "power", return_value=("TERMINATED", "42")),
                patch.object(probe, "transfer") as tx,
            ):
                self.assertEqual(watch.check(args, {"active": "proxy10"}), "off")
                self.assertTrue((runtime / "gcloud-route").exists())
                tx.assert_not_called()

    def test_error_detail_recorded_and_cleared(self):
        exc = subprocess.CalledProcessError(1, ["ssh"], stderr=b"drift\nextra line\n")
        self.assertEqual(watch.error_detail(exc), "drift")
        with tempfile.TemporaryDirectory() as root:
            status_path = Path(root) / "status.json"
            status_path.write_text(json.dumps({"result": "CalledProcessError", "detail": "old"}))
            fake_watch = Path(root) / "watch.py"
            with (
                patch.object(watch, "__file__", str(fake_watch)),
                patch.object(probe, "options", return_value=SimpleNamespace(studio=Path(root))),
                patch.object(watch, "check", side_effect=exc),
            ):
                watch.main()
            data = json.loads(status_path.read_text())
            self.assertEqual(data["result"], "CalledProcessError")
            self.assertEqual(data["detail"], "drift")
            with (
                patch.object(watch, "__file__", str(fake_watch)),
                patch.object(probe, "options", return_value=SimpleNamespace(studio=Path(root))),
                patch.object(watch, "check", return_value="off"),
            ):
                watch.main()
            data = json.loads(status_path.read_text())
            self.assertEqual(data["result"], "off")
            self.assertNotIn("detail", data)


class BootSchedule(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cron = self.root / "jobs"
        self.other = "0 6 * * * unrelated #other#\n"
        self.cron.write_text(self.other)
        self.boot = self.root / "boot.sh"
        self.job = (
            f"1,11,21,31,41,51 * * * * /bin/sh {self.root}/monitor.sh auto "
            ">/dev/null 2>&1 #fss_gcloud_quality#\n"
        )
        text = (ROOT / "boot.sh").read_text()
        for path in ["/jffs/scripts/gcloud-shunt", "/tmp/fss-gcloud-quality", "/var/spool/cron/crontabs"]:
            text = text.replace(path, str(self.root))
        text = text.replace("cut -d. -f1 /proc/uptime", "echo 60")
        self.boot.write_text(text.replace("export PATH=", f"export PATH={self.root}:"))
        (self.root / "monitor.sh").touch()
        for name, body in {
            "pidof": "test -f ready",
            "flock": "test ! -e locked",
            "logger": "exit 0",
            "cru": """case "$1" in
                l) cat jobs;;
                a) echo add >> edits
                   [ ! -e drop ] || exit 0
                   echo "$3 #$2#" >> jobs;;
                d) echo delete >> edits
                   grep -vF "#$2#" jobs > new && mv new jobs;;
                *) exit 2;;
            esac""",
            "sleep": """echo "$1" >> delays
                case $(wc -l < delays | tr -d ' ') in
                    1) touch ready drop;;
                    2) mv drop dropped;;
                    3) grep -v '#fss_gcloud_quality#' jobs > new && mv new jobs;;
                    4) mv monitor.sh stopped;;
                    *) exit 1;;
                esac""",
        }.items():
            f = self.root / name
            f.write_text("#!/bin/sh\n" + body + "\n")
            f.chmod(0o700)

    def boot_run(self, mode="ensure"):
        return subprocess.run(["bash", self.boot, mode], cwd=self.root, timeout=5).returncode

    def test_late_crond_missing_readback_and_later_cron_reset(self):
        self.assertEqual(self.boot_run("watch"), 0)
        self.assertEqual(self.cron.read_text(), self.other + self.job)
        self.assertEqual((self.root / "edits").read_text().split(), ["add"] * 3)
        self.assertEqual(self.boot_run(), 0)
        self.assertEqual((self.root / "edits").read_text().split(), ["add"] * 3)

    def test_duplicate_and_stale_job_repaired_without_editing_other_jobs(self):
        (self.root / "ready").touch()
        self.cron.write_text(self.other + self.job + self.job.replace("auto", "observe"))
        self.assertEqual(self.boot_run(), 0)
        self.assertEqual(self.cron.read_text(), self.other + self.job)

    def test_disabled_or_already_running(self):
        (self.root / "ready").touch()
        (self.root / "locked").touch()
        self.assertEqual(self.boot_run("watch"), 0)
        (self.root / "locked").unlink()
        (self.root / "disabled").touch()
        self.assertEqual(self.boot_run(), 0)
        self.assertEqual(self.cron.read_text(), self.other)
        self.assertFalse((self.root / "edits").exists())
