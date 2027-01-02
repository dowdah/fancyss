import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "integrations" / "shunt-guard"
PY = sys.executable
BASE_PATH = f"/usr/bin:/bin:/usr/sbin:/sbin:{Path(PY).parent}"

DEFAULT_KEYS = [
    "ss_basic_shunt_rules",
    "ss_basic_shunt_custom_presets",
    "ss_basic_shunt_default_node",
    "ss_basic_shunt_default_node_identity",
    "fss_node_current",
    "fss_node_current_identity",
    "ssconf_basic_node",
    "ss_basic_shunt_rule_ts",
]


def write_exec(path: Path, body: str) -> Path:
    path.write_text(body)
    path.chmod(0o700)
    return path


def b64_json(obj) -> str:
    return base64.b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode()


def b64_decode(value: str):
    return json.loads(base64.b64decode(value))


NODES = [
    {"id": "1", "identity": "id_1", "name": "HK-TEST-02-2.0倍率", "protocol": "anytls"},
    {"id": "2", "identity": "id_2", "name": "SG-TEST-02-2.0倍率", "protocol": "anytls"},
    {"id": "3", "identity": "id_3", "name": "TW-TEST-02-2.0倍率", "protocol": "anytls"},
    {"id": "4", "identity": "id_4", "name": "JP-TEST-02-2.0倍率", "protocol": "anytls"},
    {"id": "5", "identity": "id_5", "name": "US-TEST-02-2.0倍率", "protocol": "anytls"},
    {"id": "6", "identity": "id_6", "name": "HK-A-ANYTLS-5.0倍率", "protocol": "anytls"},
    {"id": "7", "identity": "id_7", "name": "SG-A-ANYTLS-2.0倍率", "protocol": "anytls"},
    {"id": "8", "identity": "id_8", "name": "TW-A-ANYTLS-1.0倍率", "protocol": "anytls"},
    {"id": "9", "identity": "id_9", "name": "TW-A-ANYTLS-1.1倍率", "protocol": "anytls"},
    {"id": "10", "identity": "id_10", "name": "JP-A-ANYTLS-0.3倍率", "protocol": "anytls"},
    {"id": "11", "identity": "id_11", "name": "JP-A-ANYTLS-1.0倍率", "protocol": "anytls"},
    {"id": "12", "identity": "id_12", "name": "JP-A-ANYTLS-5.0倍率", "protocol": "anytls"},
    {"id": "13", "identity": "id_13", "name": "US-A-ANYTLS-0.5倍率", "protocol": "anytls"},
    {"id": "14", "identity": "id_14", "name": "US-A-ANYTLS-0.1倍率", "protocol": "anytls"},
    {"id": "15", "identity": "id_15", "name": "US-A-ANYTLS-0倍率", "protocol": "anytls"},
    {"id": "16", "identity": "id_16", "name": "US-A-ANYTLS-0.8倍率", "protocol": "anytls"},
    {"id": "17", "identity": "id_17", "name": "US-A-ANYTLS-1.5倍率", "protocol": "anytls"},
    {"id": "18", "identity": "id_18", "name": "DE-A-ANYTLS-1.0倍率", "protocol": "anytls"},
    {"id": "19", "identity": "id_19", "name": "DE-A-ANYTLS-1.2倍率", "protocol": "anytls"},
    {"id": "20", "identity": "id_20", "name": "UK-A-BGP-0.8倍率", "protocol": "vless"},
]
LOADED_PORTS = {"11": 26334, "13": 26335, "9": 26336, "19": 26337}

DEFAULT_RULES = [
    {"id": "cm_recording_body", "source": "builtin", "enabled": "1",
     "preset": "custom_cm_recording_body", "target_node_id": "DIRECT"},
    {"id": "ai_preserved", "source": "builtin", "enabled": "1", "preset": "ai",
     "target_node_id": "10", "target_node_identity": "id_10"},
    {"id": "gcloud_iap", "source": "builtin", "enabled": "1", "preset": "custom_gcloud_iap",
     "custom_b64": "", "target_node_id": "19", "target_node_identity": "id_19"},
    {"id": "google_ai", "source": "builtin", "enabled": "1", "preset": "custom_google_ai",
     "target_node_id": "13", "target_node_identity": "id_13"},
    {"id": "docker_hub_pull", "source": "builtin", "enabled": "1", "preset": "custom_docker_hub_pull",
     "target_node_id": "9", "target_node_identity": "id_9"},
]


def xray_config(loaded=None):
    loaded = LOADED_PORTS if loaded is None else loaded
    outbounds = [
        {"tag": f"proxy{nid}", "protocol": "socks",
         "settings": {"servers": [{"address": "127.0.0.1", "port": port}]}}
        for nid, port in loaded.items()
    ]
    rules = [
        {"type": "field", "ruleTag": "fss_internal_direct_site", "domain": ["x.test"], "outboundTag": "direct"},
        {"type": "field", "ruleTag": "fss_cm_recording_body_domain", "domain": ["rec.test"], "outboundTag": "direct"},
        {"type": "field", "ruleTag": "fss_internal_proxy_site", "domain": ["black.test"], "outboundTag": "proxy11"},
        {"type": "field", "ruleTag": "fss_ai_preserved_domain", "domain": ["ai.test"], "outboundTag": "proxy10"},
        {"type": "field", "ruleTag": "fss_gcloud_iap_domain", "domain": ["tunnel.cloudproxy.app"], "outboundTag": "proxy19"},
        {"type": "field", "ruleTag": "fss_google_ai_domain", "domain": ["google.test"], "outboundTag": "proxy13"},
        {"type": "field", "ruleTag": "fss_docker_hub_pull_domain", "domain": ["docker.test"], "outboundTag": "proxy9"},
        {"type": "field", "ruleTag": "fss_socks_in", "inboundTag": ["socks-in"], "outboundTag": "proxy11"},
        {"type": "field", "ruleTag": "fss_status_probe", "domain": ["probe.test"], "outboundTag": "proxy11"},
        {"type": "field", "ruleTag": "fss_dns_udp_relay", "inboundTag": ["dns_udp_1"], "outboundTag": "proxy11"},
        {"type": "field", "ruleTag": "fss_default", "network": "tcp,udp", "outboundTag": "proxy11"},
    ]
    return {"outbounds": outbounds, "routing": {"rules": rules}}


class BaseHarness:
    """Creates isolated state, mock binaries, and a policy fixture."""

    def __init__(self, testcase: unittest.TestCase):
        self.tmp = tempfile.TemporaryDirectory()
        testcase.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        self.hot_state = self.root / "hot"
        (self.hot_state).mkdir()
        (self.hot_state / "applied").write_text("ok\n")
        self.db_path = self.root / "dbus.json"
        self.xray = self.root / "xray.json"
        self.policy = self.root / "policy.json"
        self.events = self.root / "events.log"
        self.uptime = self.root / "uptime"
        self.uptime.write_text("6000.00 1.00\n")
        self.meminfo = self.root / "meminfo"
        self.meminfo.write_text("MemAvailable:   81920 kB\n")
        self.sidecar = self.root / "anytls_shunt.json"
        self.probe_log = self.root / "probe.log"
        self.probe_counter = self.root / "probe.counter.json"
        self.xray_pid = self.root / "xray.pid"
        self.xray_pid.write_text("4242\n")
        self.env = {
            "SG_PATH": f"{self.bin}:{BASE_PATH}",
            "SG_STATE": str(self.state),
            "SG_POLICY": str(self.policy),
            "SG_XRAY": str(self.xray),
            "SG_SIDECAR": str(self.sidecar),
            "SG_LOCK": str(self.root / "fancyss.lock"),
            "SG_HOT_STATE": str(self.hot_state),
            "SG_WEBTEST_LOCK": str(self.root / "webtest.lock"),
            "SG_SS_CONFIG": str(self.bin / "ss_config.sh"),
            "SG_PERSIST_LOG": str(self.events),
            "SG_UPTIME": str(self.uptime),
            "SG_MEMINFO": str(self.meminfo),
            "SG_PROBE_RUNNER": str(self.bin / "probe_runner"),
            "SG_NODE_TOOL": str(self.bin / "node-tool"),
            "SG_ANYTLS_BIN": str(self.root / "anytls-zig"),
            "SG_XRAY_PID_FILE": str(self.xray_pid),
            "SG_PROBE_LOG": str(self.probe_log),
            "SG_PROBE_COUNTER": str(self.probe_counter),
            "SG_APPLY_LOG": str(self.root / "apply.log"),
            "MOCK_DB": str(self.db_path),
            "MOCK_XRAY": str(self.xray),
        }
        self.policy_data = json.loads((ROOT / "policy.json").read_text())
        self._install_common_mocks()

    def write_policy(self, mutate=None):
        data = json.loads(json.dumps(self.policy_data))
        if mutate:
            mutate(data)
        self.policy.write_text(json.dumps(data, ensure_ascii=False))

    def set_all_modes(self, mode):
        def mutate(p):
            p["global"]["default_mode"] = mode
            for t in p["targets"].values():
                t["mode"] = mode
        self.write_policy(mutate)

    def set_db(self, mapping):
        self.db_path.write_text(json.dumps(mapping))

    def get_db(self):
        return json.loads(self.db_path.read_text())

    def update_db(self, **kv):
        db = self.get_db()
        db.update({k: str(v) for k, v in kv.items()})
        self.db_path.write_text(json.dumps(db))

    def base_dbus(self, rules=None, default_id="11", default_ident="id_11"):
        rules = DEFAULT_RULES if rules is None else rules
        return {
            "ss_basic_enable": "1",
            "ss_basic_mode": "7",
            "ss_basic_shunt_hot_reload": "1",
            "ss_basic_version_local": "3.6.8",
            "ss_basic_shunt_rules": b64_json(rules),
            "ss_basic_shunt_custom_presets": b64_json([
                {"id": "custom_gcloud_iap", "label": "GCloud IAP", "policy": "proxy",
                 "description": "d", "domain_b64": "Zm9v", "ip_b64": ""}
            ]),
            "ss_basic_shunt_default_node": default_id,
            "ss_basic_shunt_default_node_identity": default_ident,
            "fss_node_current": default_id,
            "fss_node_current_identity": default_ident,
            "ssconf_basic_node": default_id,
            "ss_basic_shunt_rule_ts": "1700000000000",
            "fss_node_order": ",".join(n["id"] for n in NODES),
            "fss_node_postsave_ids": "",
        }

    def write_xray(self, config=None):
        self.xray.write_text(json.dumps(config or xray_config()))

    def write_nodes(self, nodes=None):
        return json.dumps(nodes or NODES, ensure_ascii=False)

    def run_script(self, name, *args, extra_env=None, input_text=None, timeout=60):
        env = dict(os.environ)
        env.update(self.env)
        if extra_env:
            env.update({k: str(v) for k, v in extra_env.items()})
        return subprocess.run(
            ["/bin/sh", str(ROOT / name), *map(str, args)],
            env=env,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
        )

    def history(self):
        p = self.state / "history"
        return p.read_text() if p.exists() else ""

    def _install_common_mocks(self):
        write_exec(self.bin / "dbus", f"""#!{PY}
import json, os, sys
p = os.environ["MOCK_DB"]
try:
    db = json.load(open(p))
except Exception:
    db = {{}}
args = sys.argv[1:]
if args and args[0] == "get":
    sys.stdout.write(str(db.get(args[1], "")))
elif args and args[0] == "set":
    kv = args[1] if len(args) > 1 else ""
    k, _, v = kv.partition("=")
    db[k] = v
    json.dump(db, open(p, "w"))
elif args and args[0] == "remove":
    db.pop(args[1], None)
    json.dump(db, open(p, "w"))
elif args and args[0] == "list":
    prefix = args[1] if len(args) > 1 else ""
    for k in sorted(db):
        if k.startswith(prefix):
            print(f"{{k}}={{db[k]}}")
""")
        write_exec(self.bin / "xapi-tool", f"""#!{PY}
import json, os, sys
args = sys.argv[1:]
xray = json.load(open(os.environ["MOCK_XRAY"]))
rules = xray.get("routing", {{}}).get("rules", [])
if "routing-list-rule" in args:
    live = os.environ.get("MOCK_LIVE_RULES_JSON")
    live_file = os.environ.get("MOCK_LIVE_RULES_FILE")
    if live_file and os.path.exists(live_file):
        print(open(live_file).read())
    elif live:
        print(live)
    else:
        print(json.dumps({{"rules": [{{"rule_tag": r.get("ruleTag", ""), "tag": r.get("outboundTag", "")}} for r in rules]}}))
elif "routing-test-route" in args:
    dom = ""
    if "--domain" in args:
        dom = args[args.index("--domain") + 1]
    out = None
    default = None
    for r in rules:
        tag = r.get("ruleTag", "")
        if tag == "fss_default":
            default = r.get("outboundTag")
        if dom and any(dom == d or dom.endswith("." + d.lstrip(".")) or dom == d.lstrip(".") for d in r.get("domain", []) or []):
            out = r.get("outboundTag")
            break
    print(json.dumps({{"outbound_tag": out or default or "direct"}}))
else:
    print(json.dumps({{}}))
""")
        write_exec(self.bin / "pidof", f"""#!{PY}
import os, sys
arg = sys.argv[1] if len(sys.argv) > 1 else ""
if arg == "xray":
    try:
        print(open(os.environ["SG_XRAY_PID_FILE"]).read().strip())
    except Exception:
        pass
elif arg == "crond":
    print("777")
else:
    try:
        print(open(os.environ.get("SG_PIDS_FILE", "missing")).read().strip())
    except Exception:
        pass
""")
        write_exec(self.bin / "logger", "#!/bin/sh\nexit 0\n")
        write_exec(self.bin / "sleep", "#!/bin/sh\nexit 0\n")
        write_exec(self.bin / "usleep", "#!/bin/sh\nexit 0\n")
        # default flock: succeeds; optional mutation for TOCTOU tests
        write_exec(self.bin / "flock", f"""#!{PY}
import json, os, sys
if os.environ.get("MOCK_FLOCK_BUSY") == "1":
    sys.exit(1)
if os.environ.get("MOCK_FLOCK_MUTATE"):
    p = os.environ["MOCK_DB"]
    db = json.load(open(p))
    key = os.environ["MOCK_FLOCK_MUTATE"]
    db[key] = str(db.get(key, "")) + ",99"
    json.dump(db, open(p, "w"))
sys.exit(0)
""")
        write_exec(self.bin / "probe_runner", f"""#!{PY}
import json, os, sys
node = sys.argv[1] if len(sys.argv) > 1 else ""
profile = sys.argv[2] if len(sys.argv) > 2 else "fast"
passes = int(sys.argv[3]) if len(sys.argv) > 3 else 1
spec = json.loads(os.environ.get("MOCK_PROBE_RESULTS", "{{}}"))
key = f"{{node}}:{{profile}}"
entry = spec.get(key, [0, 1000])
cp = os.environ.get("SG_PROBE_COUNTER")
try:
    counters = json.load(open(cp))
except Exception:
    counters = {{}}
max_score = 0
for _ in range(passes):
    if isinstance(entry[0], list):
        idx = counters.get(key, 0)
        counters[key] = idx + 1
        json.dump(counters, open(cp, "w"))
        rc, score = entry[min(idx, len(entry) - 1)]
    else:
        rc, score = entry
    with open(os.environ["SG_PROBE_LOG"], "a") as fh:
        fh.write(f"{{key}} rc={{rc}} score={{score}}\\n")
    if rc == 0:
        print("g204_1 204 0.20 0.10")
        print("g204_2 204 0.20 0.10")
    elif rc == 3:
        print("g204_1 204 1.50 1.00")
        print("g204_2 204 1.50 1.00")
    else:
        print("g204_1 failed timeout")
    if rc != 0:
        print(f"result {{rc}} {{score}} {{'degraded' if rc == 3 else 'failed'}}")
        sys.exit(rc)
    if int(score) > max_score:
        max_score = int(score)
print(f"result 0 {{max_score}} pass")
sys.exit(0)
""")
        write_exec(self.bin / "node-tool", f"""#!{PY}
import json, os, sys
args = sys.argv[1:]
if args and args[0] == "list":
    sys.stdout.write(os.environ.get("MOCK_NODES_JSON", "[]"))
    sys.exit(0)
if args and args[0] == "runtime-artifact":
    sys.exit(1)
sys.exit(1)
""")
        impl = self.bin / "ss_config_impl.py"
        impl.write_text(f"""#!{PY}
import base64, json, os, sys
log = os.environ.get("SG_APPLY_LOG", os.path.join(os.path.dirname(__file__), "apply.log"))
with open(log, "a") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
fail_once = os.environ.get("MOCK_APPLY_FAIL_ONCE", "")
if fail_once:
    marker = os.path.join(os.path.dirname(__file__), "apply.failed")
    if not os.path.exists(marker):
        open(marker, "w").write("1")
        sys.exit(int(fail_once))
always_fail = os.environ.get("MOCK_APPLY_ALWAYS_FAIL", "")
if always_fail:
    sys.exit(int(always_fail))
if os.environ.get("MOCK_APPLY_SKIP_UPDATE") == "1":
    sys.exit(0)
if os.environ.get("MOCK_APPLY_RESTART_XRAY") == "1":
    open(os.environ["SG_XRAY_PID_FILE"], "w").write("9999\\n")
p = os.environ["MOCK_DB"]
db = json.load(open(p))
xray = json.load(open(os.environ["MOCK_XRAY"]))
rules = json.loads(base64.b64decode(db.get("ss_basic_shunt_rules", "W10=")))
def tag_for(v):
    v = str(v)
    if v.upper() == "DIRECT":
        return "direct"
    if v.upper() == "REJECT":
        return "reject"
    return "proxy" + v
by_id = {{r.get("id"): r for r in rules}}
for r in xray.get("routing", {{}}).get("rules", []):
    rt = r.get("ruleTag", "")
    for rid in by_id:
        if rt in (f"fss_{{rid}}_domain", f"fss_{{rid}}_ip"):
            r["outboundTag"] = tag_for(by_id[rid].get("target_node_id", ""))
# effective default target (fss_node_current preferred, then default key)
cur = str(db.get("fss_node_current", ""))
dflt = str(db.get("ss_basic_shunt_default_node", ""))
eff = cur if cur.isdigit() else dflt
etag = tag_for(eff) if eff else "direct"
skip_tags = set(filter(None, os.environ.get("MOCK_APPLY_SKIP_TAGS_UPDATE", "").split(",")))
if os.environ.get("MOCK_APPLY_SKIP_SOCKS_IN_UPDATE") == "1":
    skip_tags.add("fss_socks_in")
for r in xray.get("routing", {{}}).get("rules", []):
    if r.get("ruleTag") in ("fss_default", "fss_socks_in", "fss_internal_proxy_site",
                            "fss_internal_proxy_cidr", "fss_status_probe", "fss_dns_udp_relay"):
        if r.get("ruleTag") in skip_tags:
            continue
        r["outboundTag"] = etag
rules = xray.get("routing", {{}}).get("rules", [])
if os.environ.get("MOCK_APPLY_REEMIT_BENIGN") == "1":
    import re
    pat = re.compile(r"^fss_(default(__.*)?|.*_(domain|ip)(__.*)?)$")
    for i, r in enumerate(rules):
        if not pat.match(r.get("ruleTag", "")):
            continue
        # Hot-reload re-emission: same ruleTag/outboundTag/position, but a
        # refreshed payload and a different JSON key order (raw bytes differ).
        new = {{"outboundTag": r.get("outboundTag")}}
        if "domain" in r:
            new["domain"] = list(reversed(r.get("domain", []))) + ["reload-refreshed.test"]
        if "ip" in r:
            new["ip"] = list(r.get("ip", [])) + ["192.0.2.0/24"]
        if "network" in r:
            new["network"] = r.get("network")
        new["ruleTag"] = r.get("ruleTag", "")
        new["type"] = r.get("type", "field")
        rules[i] = new
mutation = os.environ.get("MOCK_APPLY_UNMANAGED_MUTATION", "")
if os.environ.get("MOCK_APPLY_CORRUPT_UNMANAGED") == "1":
    mutation = mutation or "outbound"
if mutation == "outbound":
    for r in rules:
        if r.get("ruleTag") == "fss_internal_direct_site":
            r["outboundTag"] = "reject"
elif mutation == "add":
    rules.append({{"type": "field", "ruleTag": "fss_rogue_domain",
                   "domain": ["rogue.test"], "outboundTag": "proxy10"}})
elif mutation == "remove":
    rules[:] = [r for r in rules if r.get("ruleTag") != "fss_internal_direct_site"]
elif mutation == "reorder":
    for i, r in enumerate(rules):
        if r.get("ruleTag") == "fss_internal_direct_site":
            moved = rules.pop(i)
            rules.append(moved)
            break
elif mutation == "rename":
    for r in rules:
        if r.get("ruleTag") == "fss_internal_direct_site":
            r["ruleTag"] = "fss_internal_direct_site_copy"
            break
elif mutation == "many":
    for i in range(600):
        rules.append({{"type": "field", "ruleTag": f"fss_bulk_{{i}}_domain",
                       "domain": [f"b{{i}}.test"], "outboundTag": "proxy10"}})
if os.environ.get("MOCK_APPLY_CORRUPT_DBUS_RULES") == "1":
    marker = os.path.join(os.path.dirname(__file__), "dbus.corrupted")
    if not os.path.exists(marker):
        open(marker, "w").write("1")
        db["ss_basic_shunt_rules"] = "W10="
        json.dump(db, open(p, "w"))
json.dump(xray, open(os.environ["MOCK_XRAY"], "w"))
if os.environ.get("MOCK_APPLY_CORRUPT_XRAY_JSON") == "1":
    open(os.environ["MOCK_XRAY"], "w").write("{{ truncated")
drift = os.environ.get("MOCK_APPLY_DRIFT_LIVE", "")
if drift:
    open(drift, "w").write('{{"rules":[]}}')
sys.exit(0)
""")
        impl.chmod(0o700)
        write_exec(self.bin / "ss_config.sh", f"""#!/bin/sh
exec "{PY}" "{impl}" "$@"
""")
        # curl default mock (not used unless probes tests override)
        write_exec(self.bin / "curl-fancyss", "#!/bin/sh\nexit 28\n")


class SyntaxTests(unittest.TestCase):
    def test_all_scripts_pass_sh_n(self):
        scripts = sorted(p for p in ROOT.glob("*.sh"))
        self.assertGreaterEqual(len(scripts), 11)
        for script in scripts:
            with self.subTest(script=script.name):
                p = subprocess.run(["/bin/sh", "-n", str(script)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_policy_json_valid_and_all_targets_observe(self):
        policy = json.loads((ROOT / "policy.json").read_text())
        self.assertEqual(policy["version"], 1)
        self.assertEqual(policy["global"]["default_mode"], "observe")
        self.assertTrue(policy["targets"])
        for name, cfg in policy["targets"].items():
            self.assertEqual(cfg["mode"], "observe", name)
        self.assertTrue(policy["night_migrate"]["enabled"])
        self.assertEqual(policy["targets"]["gcloud_iap"]["region_pool_mode"], "shared")
        self.assertIn("iap_full", policy["targets"]["gcloud_iap"]["probe_profile"])
        self.assertEqual(policy["schedule"]["cron_minutes"], "1,6,11,16,21,26,31,36,41,46,51,56")
        self.assertTrue(policy["night_migrate"]["min_effective_gain_pct"] > 0)
        # schedule avoids airport-node-dns :00/:10 and never repeats a minute
        minutes = [int(x) for x in policy["schedule"]["cron_minutes"].split(",")]
        self.assertTrue(all(m % 10 not in (0,) for m in minutes))
        self.assertEqual(len(minutes), len(set(minutes)))



class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_policy()
        self.h.write_xray(xray_config({"11": 26334, "13": 26335, "9": 26336, "19": 26337}))
        self.h.write_nodes()
        self.h.env["MOCK_NODES_JSON"] = self.h.write_nodes()

    def catalog(self, extra_env=None):
        out = self.h.root / "catalog.json"
        r = self.h.run_script("catalog.sh", out, extra_env=extra_env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(out.read_text())

    def test_parses_all_20_nodes_region_tier_rate_and_loaded_ports(self):
        data = self.catalog()
        nodes = {n["id"]: n for n in data["nodes"]}
        self.assertEqual(len(nodes), 20)
        self.assertEqual(nodes["10"]["region"], "JP")
        self.assertEqual(nodes["10"]["rate"], 0.3)
        self.assertEqual(nodes["10"]["tier"], "prod")
        self.assertTrue(nodes["10"]["probeable"])
        self.assertEqual(nodes["3"]["tier"], "test")
        self.assertEqual(nodes["3"]["rate"], 2.0)
        self.assertEqual(nodes["15"]["rate"], 0)
        self.assertEqual(nodes["19"]["rate"], 1.2)
        self.assertEqual(nodes["20"]["protocol"], "vless")
        self.assertFalse(nodes["20"]["probeable"])
        self.assertEqual(nodes["20"]["region"], "UK")
        for nid, port in LOADED_PORTS.items():
            self.assertEqual(nodes[nid]["loaded_port"], port)
            self.assertTrue(nodes[nid]["loaded"])
        self.assertIsNone(nodes["10"]["loaded_port"])
        self.assertFalse(nodes["10"]["loaded"])
        self.assertEqual(nodes["12"]["rate"], 5.0)
        self.assertEqual(nodes["6"]["region"], "HK")

    def test_numeric_protocol_aliases_exclusion_and_no_credentials(self):
        nodes = [
            {"id": "1", "identity": "a", "name": "日本-A-ANYTLS-0.5倍率", "protocol": "9"},
            {"id": "2", "identity": "b", "name": "香港-A-ANYTLS-1x", "protocol": "anytls"},
            {"id": "3", "identity": "secret_id", "name": "US-A-NOPE-0.2x", "protocol": "anytls",
             "server": "sensitive.example", "password": "pw-123"},
            {"id": "4", "identity": "d", "name": "Mars-A-ANYTLS-1.0倍率", "protocol": "anytls"},
            {"id": "x", "identity": "e", "name": "JP-A-bad-id", "protocol": "anytls"},
            {"id": "5", "identity": "f", "name": "随机节点", "protocol": "vless", "type": "4"},
        ]
        self.h.env["MOCK_NODES_JSON"] = json.dumps(nodes, ensure_ascii=False)
        def mutate(p):
            p["global"]["exclude_identities"] = ["secret_id"]
            p["global"]["exclude_name_regex"] = "^Mars-"
        self.h.write_policy(mutate)
        # server/password are not part of node-tool list view; inject malformed extra fields anyway
        data = self.catalog()
        out = {n["id"]: n for n in data["nodes"]}
        self.assertEqual(sorted(out), ["1", "2", "3", "4", "5"])
        self.assertEqual(out["1"]["region"], "JP")
        self.assertEqual(out["1"]["rate"], 0.5)
        self.assertTrue(out["1"]["probeable"])
        self.assertEqual(out["2"]["region"], "HK")
        self.assertEqual(out["2"]["rate"], 1.0)  # "1x"
        self.assertTrue(out["3"]["excluded"])
        self.assertEqual(out["4"]["region"], "OTHER")
        self.assertTrue(out["4"]["excluded"])
        self.assertEqual(out["5"]["region"], "OTHER")
        self.assertFalse(out["5"]["probeable"])
        # lowercase prefix is canonicalized; regex exclusion is read from global
        nodes.append({"id": "6", "identity": "g", "name": "jp-A-ANYTLS-1.0倍率", "protocol": "anytls"})
        self.h.env["MOCK_NODES_JSON"] = json.dumps(nodes, ensure_ascii=False)
        data2 = self.catalog()
        self.assertEqual({n["id"]: n for n in data2["nodes"]}["6"]["region"], "JP")
        raw = (self.h.root / "catalog.json").read_text()
        self.assertNotIn("sensitive.example", raw)
        self.assertNotIn("pw-123", raw)

    def test_explicit_rate_unit_beats_model_code_x(self):
        nodes = [
            {"id": "1", "identity": "a", "name": "JP-02X-0.3倍率", "protocol": "anytls"},
            {"id": "2", "identity": "b", "name": "US-A-ANYTLS-1.5x", "protocol": "anytls"},
            {"id": "3", "identity": "c", "name": "TW-2XNODE-0.8倍", "protocol": "anytls"},
        ]
        self.h.env["MOCK_NODES_JSON"] = json.dumps(nodes, ensure_ascii=False)
        out = {n["id"]: n for n in self.catalog()["nodes"]}
        self.assertEqual(out["1"]["rate"], 0.3)
        self.assertEqual(out["2"]["rate"], 1.5)
        self.assertEqual(out["3"]["rate"], 0.8)

    def test_loaded_port_filter_rejects_non_local_or_malformed_outbounds(self):
        self.h.write_xray({"outbounds": [
            {"tag": "proxy10", "protocol": "socks", "settings": {"servers": [{"address": "10.0.0.1", "port": 1}]}},
            {"tag": "proxyX", "protocol": "socks", "settings": {"servers": [{"address": "127.0.0.1", "port": 2}]}},
            {"tag": "proxy9", "protocol": "vless", "settings": {"servers": [{"address": "127.0.0.1", "port": 3}]}},
            {"tag": "proxy8", "protocol": "socks", "settings": {"servers": [{"address": "127.0.0.1", "port": "4"}]}},
            {"tag": "proxy11", "protocol": "socks", "settings": {"servers": [{"address": "127.0.0.1", "port": 26334}]}},
        ]})
        by_id = {n["id"]: n for n in self.catalog()["nodes"]}
        for nid in ("8", "9", "10"):
            self.assertFalse(by_id[nid]["loaded"], nid)
            self.assertIsNone(by_id[nid]["loaded_port"], nid)
        self.assertTrue(by_id["11"]["loaded"])
        self.assertEqual(by_id["11"]["loaded_port"], 26334)
        self.h.xray.write_text("{bad json")
        by_id2 = {n["id"]: n for n in self.catalog()["nodes"]}
        self.assertTrue(all(not n["loaded"] for n in by_id2.values()))

    def test_node_tool_failure_and_bad_json(self):
        bad = write_exec(self.h.root / "bad-tool", f"#!{PY}\nprint('not json')\n")
        r = self.h.run_script("catalog.sh", self.h.root / "c.json", extra_env={"SG_NODE_TOOL": bad})
        self.assertEqual(r.returncode, 1)
        fail = write_exec(self.h.root / "fail-tool", "#!/bin/sh\nexit 3\n")
        r = self.h.run_script("catalog.sh", self.h.root / "c.json", extra_env={"SG_NODE_TOOL": fail})
        self.assertEqual(r.returncode, 1)
        self.assertIn("catalog_failed", self.h.events.read_text())


class ProbesTests(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_policy()
        self.curl_log = self.h.root / "curl.log"

    def _curl(self, body):
        write_exec(self.h.bin / "curl-fancyss", "#!/bin/sh\n" + f'echo "$*" >> "{self.curl_log}"\n' + body + "\n")

    def probe(self, profile):
        return self.h.run_script("probes.sh", "19244", profile)

    def test_fast_pass_slow_and_hard_failure_with_diagnostic(self):
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.20 0.10" ;;
            *) echo "404 0 100 0.30 0.20" ;;
        esac""")
        r = self.probe("fast")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("result 0 800 pass", r.stdout)
        self.assertIn("g204_1 204", r.stdout)
        self.assertNotIn("cp204", r.stdout)

        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 2.20 0.10" ;;
        esac""")
        r = self.probe("fast")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("degraded", r.stdout)

        self.curl_log.write_text("")
        self._curl("""case "$*" in
            *gstatic*) exit 35 ;;
            *cp.cloudflare*) echo "204 0 0 0.30 0.20" ;;
        esac""")
        r = self.probe("fast")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("g204_1 failed tls_eof", r.stdout)
        self.assertIn("cp204 204", r.stdout)
        self.assertIn("result 1 0 failed", r.stdout)

    def test_light_profiles_service_legs_and_exit_codes(self):
        base = """case "$*" in
            *generate_204*) echo "204 0 0 0.20 0.10" ;;
            *generativelanguage*) %s ;;
            *api.openai.com*) %s ;;
            *registry-1.docker.io*) %s ;;
        esac"""
        # google_light accepts 200|404, fails on other codes
        self._curl(base % ('echo "404 0 100 0.50 0.30"', 'echo "403 0 100 0.50 0.30"', 'echo "403 0 100 0.50 0.30"'))
        r = self.probe("google_light")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("result 0 1600 pass", r.stdout)
        self._curl(base % ('echo "403 0 100 0.50 0.30"', 'echo "401 0 100 0.50 0.30"', 'echo "401 0 100 0.50 0.30"'))
        self.assertEqual(self.probe("google_light").returncode, 1)
        # ai_light: 401 allowed, 403 rejected
        self.assertEqual(self.probe("ai_light").returncode, 0)
        self._curl(base % ('echo "404 0 100 0.50 0.30"', 'echo "403 0 100 0.50 0.30"', 'echo "401 0 100 0.50 0.30"'))
        self.assertEqual(self.probe("ai_light").returncode, 1)
        # docker_light
        self.assertEqual(self.probe("docker_light").returncode, 0)
        # service leg too slow -> soft degraded
        self._curl(base % ('echo "404 0 100 0.50 0.30"', 'echo "401 0 100 0.50 0.30"', 'echo "401 0 100 3.00 2.50"'))
        self.assertEqual(self.probe("docker_light").returncode, 3)

    def test_iap_head_only_checks_iap_and_compute(self):
        self.curl_log.write_text("")
        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) echo "404 0 100 0.30 0.20" ;;
            *compute.googleapis.com*) echo "404 0 100 0.40 0.30" ;;
            *) exit 1 ;;
        esac""")
        r = self.probe("iap_head")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("result 0 0 pass", r.stdout)
        log = self.curl_log.read_text()
        self.assertIn("tunnel.cloudproxy.app", log)
        self.assertIn("compute.googleapis.com", log)
        self.assertNotIn("gstatic", log)
        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) exit 28 ;;
            *) echo "404 0 100 0.40 0.30" ;;
        esac""")
        self.assertEqual(self.probe("iap_head").returncode, 1)

    def test_iap_full_scores_degraded_up_and_hard_failures(self):
        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) echo "404 0 100 0.30 0.20" ;;
            *mtls*) echo "404 0 100 0.30 0.20" ;;
            *compute.googleapis.com*) echo "404 0 100 0.50 0.30" ;;
            *googlechrome*) echo "206 0 393216 1.00 0.50" ;;
            *__up*) cat >/dev/null; echo "200 393216 0 0.90 0.80" ;;
            *) echo "500 0 100 9 9" ;;
        esac""")
        r = self.probe("iap_full")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("result 0 7100 pass", r.stdout)

        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) echo "404 0 100 0.30 0.20" ;;
            *mtls*) echo "404 0 100 0.30 0.20" ;;
            *compute.googleapis.com*) echo "404 0 100 0.50 0.30" ;;
            *googlechrome*) echo "206 0 393216 1.00 0.50" ;;
            *__up*) cat >/dev/null; exit 28 ;;
        esac""")
        r = self.probe("iap_full")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("result 3 34400 degraded_up", r.stdout)

        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) echo "404 0 100 0.30 0.20" ;;
            *mtls*) echo "404 0 100 0.30 0.20" ;;
            *compute.googleapis.com*) echo "404 0 100 0.50 0.30" ;;
            *googlechrome*) echo "206 0 1000 1.00 0.50" ;;
            *__up*) cat >/dev/null; echo "200 393216 0 0.90 0.80" ;;
        esac""")
        self.assertEqual(self.probe("iap_full").returncode, 1)

        self._curl("""case "$*" in
            *mtls*) exit 35 ;;
            *tunnel.cloudproxy.app*) echo "404 0 100 0.30 0.20" ;;
            *) echo "404 0 100 0.50 0.30" ;;
        esac""")
        r = self.probe("iap_full")
        self.assertEqual(r.returncode, 1)
        self.assertIn("mtls failed tls_eof", r.stdout)

    def test_curl_arguments_are_intact_for_gdown_and_up(self):
        argv_log = self.h.root / "argv.jsonl"
        write_exec(self.h.bin / "curl-fancyss", f"""#!{PY}
import json, sys
args = sys.argv[1:]
open({str(argv_log)!r}, "a").write(json.dumps(args) + "\\n")
if any("__up" in a for a in args):
    sys.stdin.read()
    print("200 393216 0 0.90 0.80")
elif any("googlechrome" in a for a in args):
    print("206 0 393216 1.00 0.50")
else:
    print("404 0 100 0.30 0.20")
""")
        r = self.probe("iap_full")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        calls = [json.loads(line) for line in argv_log.read_text().splitlines()]
        self.assertEqual(len(calls), 6)
        for args in calls:
            self.assertNotIn("", args)
            self.assertTrue(args[-1].startswith("https://"), args)
        gdown = [a for a in calls if any("googlechrome" in x for x in a)][0]
        self.assertIn("-r", gdown)
        self.assertIn("0-393215", gdown)
        up = [a for a in calls if any("__up" in x for x in a)][0]
        self.assertIn("--data-binary", up)
        self.assertEqual(up[-1], "https://speed.cloudflare.com/__up")

    def test_held_and_invalid_args(self):
        self._curl("""case "$*" in
            *tunnel.cloudproxy.app*) echo "404 0.30" ;;
        esac""")
        r = self.probe("held")
        self.assertEqual(r.returncode, 0)
        self.assertIn("held 404 0.30", r.stdout)
        self.assertEqual(self.h.run_script("probes.sh", "80", "fast").returncode, 2)
        self.assertEqual(self.h.run_script("probes.sh", "19244", "nope").returncode, 2)

    def test_default_full_pass_degraded_partial_and_cfdown_fallback(self):
        # Healthy 384 KiB download: cfdown must NOT be called.
        self.curl_log.write_text("")
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.40 0.20" ;;
            *googlechrome*) echo "206 0 393216 0.90 0.40" ;;
            *speed.cloudflare.com/__down*) echo "200 0 262144 0.70 0.30" ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # g1=0.40, g2=0.40, ttfb=0.40, body=0.50 -> 1000*(0.4+0.8+0.4+2.5)=4100
        self.assertIn("result 0 4100 pass", r.stdout)
        self.assertNotIn("__down", self.curl_log.read_text())

        # Soft slow complete 206 (body=2.56s > 1.6s): rc=3 degraded, cfdown still skipped.
        self.curl_log.write_text("")
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.45 0.20" ;;
            *googlechrome*) echo "206 0 393216 2.96 0.40" ;;
            *speed.cloudflare.com/__down*) echo "200 0 262144 0.70 0.30" ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("degraded", r.stdout)
        self.assertNotIn("__down", self.curl_log.read_text())

        # Partial-byte rc=28 timeout on gdown (code=206 && dl>0) + cfdown partial -> rc=3 degraded high Q.
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.45 0.20" ;;
            *googlechrome*) echo "206 0 262144 8.00 0.50"; exit 28 ;;
            *speed.cloudflare.com/__down*) echo "200 0 131072 6.00 0.50"; exit 28 ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("gdown_partial 206", r.stdout)
        self.assertIn("cfdown_partial 200", r.stdout)
        self.assertIn("result 3 ", r.stdout)
        score = int([l for l in r.stdout.splitlines() if l.startswith("result ")][0].split()[2])
        self.assertGreater(score, 50000)

        # rc=28 with non-206 status (e.g. 502) or dl=0 is NOT partial download -> hard fail when cfdown also fails.
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.45 0.20" ;;
            *googlechrome*) echo "502 0 5000 8.00 0.50"; exit 28 ;;
            *speed.cloudflare.com/__down*) exit 28 ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("result 1 0 failed", r.stdout)

        # Origin HTTP 404 on gdown + healthy cfdown -> 0 pass_fallback.
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.40 0.20" ;;
            *googlechrome*) echo "404 0 100 0.30 0.20" ;;
            *speed.cloudflare.com/__down*) echo "200 0 262144 0.70 0.30" ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 0, r.stdout)
        # cfdown body=0.40 -> body_eq=0.60 -> 1000*(0.4+0.8+0.3+3.0)=4500
        self.assertIn("result 0 4500 pass_fallback", r.stdout)

        # gdown partial timeout + healthy cfdown -> 3 degraded_gdown (Q_cf + 8000).
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.40 0.20" ;;
            *googlechrome*) echo "206 0 100000 8.00 0.50"; exit 28 ;;
            *speed.cloudflare.com/__down*) echo "200 0 262144 0.70 0.30" ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("result 3 12500 degraded_gdown", r.stdout)

        # g204_1 fail-fast skips g204_2 and gdown; runs cp204 diagnostic.
        self.curl_log.write_text("")
        self._curl("""case "$*" in
            *gstatic*) exit 28 ;;
            *cp.cloudflare*) echo "204 0 0 0.30 0.20" ;;
            *googlechrome*) echo "206 0 393216 0.90 0.40" ;;
        esac""")
        r = self.probe("default_full")
        self.assertEqual(r.returncode, 1, r.stdout)
        log_lines = self.curl_log.read_text().splitlines()
        self.assertEqual(len(log_lines), 2, log_lines)
        self.assertIn("gstatic", log_lines[0])
        self.assertIn("cp.cloudflare", log_lines[1])

    def test_docker_full_pass_and_degraded(self):
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.40 0.20" ;;
            *registry-1.docker.io*) echo "401 0 100 0.50 0.30" ;;
            *googlechrome*) echo "206 0 393216 0.90 0.40" ;;
        esac""")
        r = self.probe("docker_full")
        self.assertEqual(r.returncode, 0, r.stdout)
        # g1=0.40, docker=0.50, ttfb=0.40, body=0.50 -> 1000*(0.4+1.0+0.4+2.5)=4300
        self.assertIn("result 0 4300 pass", r.stdout)
        self._curl("""case "$*" in
            *generate_204*) echo "204 0 0 0.40 0.20" ;;
            *registry-1.docker.io*) echo "401 0 100 0.50 0.30" ;;
            *googlechrome*) echo "206 0 393216 3.00 0.40" ;;
        esac""")
        r = self.probe("docker_full")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("degraded", r.stdout)


class ProbeRunnerTests(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_policy()
        self.h.write_xray({
            "outbounds": [{"tag": "proxy11", "protocol": "socks",
                           "settings": {"servers": [{"address": "127.0.0.1", "port": 19244}]}}]
        })
        self.h.sidecar.write_text(json.dumps({"endpoints": [{"listen": "127.0.0.1:19244", "server": "fixture"}]}))
        self.curl_log = self.h.root / "curl.log"
        write_exec(self.h.bin / "curl-fancyss", f"""#!/bin/sh
echo "$*" >> "{self.curl_log}"
case "$*" in
  *generate_204*) echo "204 0 0 0.20 0.10" ;;
  *) echo "404 0 100 0.30 0.20" ;;
esac
""")
        write_exec(self.h.bin / "node-tool", f"""#!{PY}
import json, os, sys
args = sys.argv[1:]
if args and args[0] == "runtime-artifact":
    out = args[args.index("--output-dir") + 1]
    nid = args[args.index("--ids") + 1]
    os.makedirs(os.path.join(out, "nodes"), exist_ok=True)
    body = json.loads(os.environ.get("MOCK_ARTIFACT_JSON", "{{}}")).get(nid, {{}})
    with open(os.path.join(out, "nodes", nid + "_outbounds.json"), "w") as fh:
        json.dump(body.get("outbounds", {{"tag": "proxy" + nid, "protocol": "socks"}}), fh)
    if body.get("endpoint") is not None:
        with open(os.path.join(out, "nodes", nid + "_anytls_endpoint.json"), "w") as fh:
            json.dump(body["endpoint"], fh)
    sys.exit(body.get("rc", 0))
sys.exit(1)
""")
        self.spawn_pid = self.h.root / "spawned.pid"
        self.spawn_log = self.h.root / "spawn.log"
        write_exec(self.h.root / "anytls-zig", """#!/bin/sh
echo started >> "$SG_SPAWN_LOG"
echo $$ > "$SG_SPAWN_PID"
exec /bin/sleep 30
""")
        self.h.env["SG_SPAWN_LOG"] = str(self.spawn_log)
        self.h.env["SG_SPAWN_PID"] = str(self.spawn_pid)
        write_exec(self.h.bin / "netstat", f"""#!{PY}
import os, sys, time
pf = os.environ["SG_SPAWN_PID"]
for _ in range(100):
    if os.path.exists(pf):
        try:
            pid = open(pf).read().strip()
            if pid:
                print(f"tcp 0 0 127.0.0.1:{{os.environ.get('SG_PROBE_PORT','39672')}} 0.0.0.0:* LISTEN {{pid}}/probe-anytls")
                break
        except Exception:
            pass
    time.sleep(0.01)
""")
        self.h.env["MOCK_ARTIFACT_JSON"] = json.dumps({
            "11": {"endpoint": {"listen": "127.0.0.1:0", "server": "fixture"}},
            "8": {"endpoint": {"listen": "127.0.0.1:0", "server": "fixture"}},
            "20": {"outbounds": {"tag": "proxy20", "protocol": "vless"}},
        })

    def mem(self, kib):
        self.h.meminfo.write_text(f"MemAvailable:   {kib} kB\n")

    def runner(self, nid, profile="fast", passes=None, env=None):
        args = [nid, profile] if passes is None else [nid, profile, str(passes)]
        return self.h.run_script("probe_runner.sh", *args, extra_env=env, timeout=15)

    def test_loaded_node_uses_live_port_with_24m_threshold(self):
        self.mem(30720)
        r = self.runner("11")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("result 0 800 pass", r.stdout)
        self.assertIn("19244", self.curl_log.read_text())
        self.assertFalse(self.spawn_log.exists())
        self.mem(20000)
        self.assertEqual(self.runner("11").returncode, 2)

    def test_unloaded_node_spawns_private_listener_only_with_48m(self):
        self.mem(30720)
        self.assertEqual(self.runner("8").returncode, 2)
        self.assertFalse(self.spawn_log.exists())
        self.mem(52000)
        r = self.runner("8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.spawn_log.exists())
        self.assertIn("39672", self.curl_log.read_text())
        # hold skips full bulk probes (both primary and legacy hold), pending/webtest/lock skips as rc 2
        (self.h.state / "hold").touch()
        for bp in ("iap_full", "default_full", "docker_full"):
            self.assertEqual(self.runner("11", bp).returncode, 2, bp)
        (self.h.state / "hold").unlink()
        legacy = self.h.root / "legacy-hold"
        legacy.mkdir(exist_ok=True)
        (legacy / "hold").touch()
        for bp in ("iap_full", "default_full", "docker_full"):
            self.assertEqual(self.runner("11", bp, env={"SG_LEGACY_STATE": str(legacy)}).returncode, 2, bp)
        (self.h.hot_state / "pending").touch()
        self.assertEqual(self.runner("11").returncode, 2)
        (self.h.hot_state / "pending").unlink()
        self.h.env["MOCK_FLOCK_BUSY"] = "1"
        self.assertEqual(self.runner("11", env={"MOCK_FLOCK_BUSY": "1"}).returncode, 2)
        del self.h.env["MOCK_FLOCK_BUSY"]

    def test_multi_pass_reuses_single_probe_anytls_and_reports_max_score(self):
        self.mem(52000)
        cnt = self.h.root / "cnt"
        write_exec(self.h.bin / "curl-fancyss", f"""#!{PY}
import os, sys
cpath = {str(cnt)!r}
n = int(open(cpath).read()) if os.path.exists(cpath) else 0
n += 1
open(cpath, "w").write(str(n))
open({str(self.curl_log)!r}, "a").write(f"{{n}}\\n")
# 6 calls = 3 fast passes (2 legs each); pass 2 is slower (0.35s) -> max score 1400
if n in (3, 4):
    print("204 0 0 0.35 0.10")
else:
    print("204 0 0 0.20 0.10")
""")
        r = self.runner("8", "fast", passes=3)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.spawn_log.read_text().splitlines()), 1)
        self.assertEqual(len(self.curl_log.read_text().splitlines()), 6)
        self.assertTrue(r.stdout.strip().endswith("result 0 1400 pass"), r.stdout)

        # Early exit on pass 2 failure stops before pass 3.
        self.spawn_log.unlink()
        self.curl_log.unlink()
        cnt.unlink()
        write_exec(self.h.bin / "curl-fancyss", f"""#!{PY}
import os, sys
cpath = {str(cnt)!r}
n = int(open(cpath).read()) if os.path.exists(cpath) else 0
n += 1
open(cpath, "w").write(str(n))
open({str(self.curl_log)!r}, "a").write(f"{{n}}\\n")
if n == 3:
    sys.exit(28)
print("204 0 0 0.20 0.10")
""")
        r = self.runner("8", "fast", passes=3)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(len(self.spawn_log.read_text().splitlines()), 1)
        # 2 legs (pass 1) + 1 fail-fast leg (pass 2) + 1 cp204 diagnostic = 4 calls
        self.assertEqual(len(self.curl_log.read_text().splitlines()), 4)

    def test_vless_and_sidecar_mismatch_are_skipped(self):
        self.mem(52000)
        self.assertEqual(self.runner("20").returncode, 2)
        # loaded port exists but sidecar endpoint does not match -> skip
        self.h.sidecar.write_text(json.dumps({"endpoints": [{"listen": "127.0.0.1:19244", "server": "other"}]}))
        self.assertEqual(self.runner("11").returncode, 2)
        # node-tool failure -> skip
        write_exec(self.h.bin / "node-tool", "#!/bin/sh\nexit 1\n")
        self.assertEqual(self.runner("11").returncode, 2)



class PolicyEvalBase(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_xray()
        self.h.set_db(self.h.base_dbus())
        self.h.env["MOCK_NODES_JSON"] = self.h.write_nodes()
        self.h.env["SG_HOUR"] = "12"
        self.h.env["SG_MINUTE"] = "01"
        self.h.env["MOCK_PROBE_RESULTS"] = "{}"
        # disable background candidate scan unless a test enables it
        self._policy_opts = {"scan": False, "extra": None}
        self.write_policy()

    def write_policy(self):
        modes = getattr(self, "modes", None)
        mutate_extra = getattr(self, "policy_mutate", None)

        def mutate(p):
            if self._policy_opts["scan"]:
                p["global"]["candidate_scan_interval_sec"] = 1200
            else:
                p["global"]["candidate_scan_interval_sec"] = 1000000
            if modes is not None:
                for t, cfg in p["targets"].items():
                    cfg["mode"] = modes.get(t, "off")
            if mutate_extra:
                mutate_extra(p)
            if self._policy_opts["extra"]:
                self._policy_opts["extra"](p)
        self.h.write_policy(mutate)
        if not self._policy_opts["scan"]:
            (self.h.state / "last_candidate_scan").write_text("6000\n")

    def probes(self, spec):
        self.h.env["MOCK_PROBE_RESULTS"] = json.dumps(spec)

    def at(self, now, hour=None, minute=None):
        self.h.uptime.write_text(f"{now}.00 1.00\n")
        if hour is not None:
            self.h.env["SG_HOUR"] = hour
        if minute is not None:
            self.h.env["SG_MINUTE"] = minute

    def set_score(self, ident, profile, score, epoch=6000):
        d = self.h.state / "nodes" / ident
        d.mkdir(parents=True, exist_ok=True)
        (d / f"score.{profile}").write_text(f"{epoch} {score}\n")

    def node_state(self, ident, name):
        p = self.h.state / "nodes" / ident / name
        return p.read_text().strip() if p.exists() else None

    def target_state(self, target, name):
        p = self.h.state / "targets" / target / name
        return p.read_text().strip() if p.exists() else None

    def catalog(self):
        r = self.h.run_script("catalog.sh", self.h.state / "catalog.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((self.h.state / "catalog.json").read_text())

    def eval(self, action="auto", tick="full", extra_env=None, assert_rc=True):
        self.catalog()
        r = self.h.run_script("policy_eval.sh", action, tick, self.h.state / "plan.tsv", extra_env=extra_env)
        if assert_rc:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.last = r
        return self.plan_lines()

    def plan_lines(self):
        out = []
        p = self.h.state / "plan.tsv"
        if not p.exists():
            return out
        for line in p.read_text().splitlines():
            f = line.split("\t")
            if len(f) >= 11:
                out.append(dict(
                    priority=f[0], action=f[1], target=f[2], from_id=f[3], from_ident=f[4],
                    to_id=f[5], to_ident=f[6], to_loaded=f[7], score_cand=f[8], score_cur=f[9],
                    reason=f[10]))
        return out

    def apply_plan(self, lines):
        db = self.h.get_db()
        rules = b64_decode(db["ss_basic_shunt_rules"])
        policy = json.loads(self.h.policy.read_text())
        for l in lines:
            cfg = policy["targets"][l["target"]]
            if cfg.get("kind", "rule") == "rule":
                rid = cfg.get("rule_id", l["target"])
                for r in rules:
                    if r["id"] == rid:
                        r["target_node_id"] = l["to_id"]
                        r["target_node_identity"] = l["to_ident"]
            else:
                db["ss_basic_shunt_default_node"] = l["to_id"]
                db["ss_basic_shunt_default_node_identity"] = l["to_ident"]
                db["fss_node_current"] = l["to_id"]
                db["fss_node_current_identity"] = l["to_ident"]
                db["ssconf_basic_node"] = l["to_id"]
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)

    def set_rules(self, mutate):
        db = self.h.get_db()
        rules = b64_decode(db["ss_basic_shunt_rules"])
        mutate(rules)
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)

    def set_default(self, nid, ident):
        db = self.h.get_db()
        db["ss_basic_shunt_default_node"] = nid
        db["ss_basic_shunt_default_node_identity"] = ident
        db["fss_node_current"] = nid
        db["fss_node_current_identity"] = ident
        db["ssconf_basic_node"] = nid
        self.h.set_db(db)

    def probe_log(self):
        p = self.h.root / "probe.log"
        return p.read_text() if p.exists() else ""

    def pending_files(self):
        return list(self.h.state.glob("targets/*/pending"))


class DriftAndManualTests(PolicyEvalBase):
    modes = {t: "auto" for t in ("default", "ai_preserved", "gcloud_iap", "google_ai", "docker_hub_pull")}

    def test_baseline_then_manual_switch_resets_state(self):
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("manual_baseline docker_hub_pull", self.h.history())
        self.assertEqual(self.target_state("docker_hub_pull", "active_id"), "9")
        self.assertEqual(self.target_state("default", "active_id"), "11")

        # Web UI manual switch: id and identity move together to node 8.
        self.set_rules(lambda rules: [
            r.update(target_node_id="8", target_node_identity="id_8") if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        # Seed non-zero streaks/cooldown to prove manual switch resets them.
        (self.h.state / "targets" / "docker_hub_pull" / "fail_streak").write_text("2\n")
        (self.h.state / "targets" / "docker_hub_pull" / "slow_streak").write_text("2\n")
        (self.h.state / "targets" / "docker_hub_pull" / "emergency_auto").write_text("1\n")
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("manual_switch docker_hub_pull 9->8", self.h.history())
        self.assertEqual(self.target_state("docker_hub_pull", "active_id"), "8")
        self.assertEqual(self.target_state("docker_hub_pull", "active_identity"), "id_8")
        self.assertEqual(self.target_state("docker_hub_pull", "fail_streak"), "0")
        self.assertEqual(self.target_state("docker_hub_pull", "slow_streak"), "0")
        self.assertEqual(self.target_state("docker_hub_pull", "emergency_auto"), "0")
        self.assertEqual(self.target_state("docker_hub_pull", "last_switch"), "6000")
        self.assertEqual(self.target_state("docker_hub_pull", "night_last_switch"), "6000")

    def test_subscription_id_reorder_reconciles_without_failover(self):
        # Subscription reorder: id 8 now belongs to another node, while the
        # requested identity id_9 moved to id 9. docker_hub_pull's TW pool is legal.
        self.set_rules(lambda rules: [
            r.update(target_node_id="8", target_node_identity="id_9") if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "reconcile")
        self.assertEqual(l["target"], "docker_hub_pull")
        self.assertEqual(l["from_id"], "8")
        self.assertEqual(l["from_ident"], "id_8")
        self.assertEqual(l["to_id"], "9")
        self.assertEqual(l["to_ident"], "id_9")
        self.assertIn("drift_reconcile docker_hub_pull 8->9", self.h.history())
        self.assertTrue((self.h.state / "targets" / "docker_hub_pull" / "pending").exists())
        self.assertIsNone(self.node_state("id_8", "quarantine_until"))
        self.assertIsNone(self.target_state("docker_hub_pull", "fail_streak"))

        # Commit applies the corrected id; next tick finalizes pending without re-drifting.
        self.apply_plan(plan)
        plan2 = self.eval()
        self.assertEqual(plan2, [])
        self.assertIn("committed reconcile docker_hub_pull -> 9", self.h.history())
        self.assertEqual(self.target_state("docker_hub_pull", "active_id"), "9")
        self.assertEqual(self.target_state("docker_hub_pull", "active_identity"), "id_9")
        self.assertEqual(self.target_state("docker_hub_pull", "fail_streak"), "0")

    def test_drift_reconcile_out_of_pool_forces_failover(self):
        # google_ai resolves identity id_6 (HK) which is denied for that target.
        self.set_rules(lambda rules: [
            r.update(target_node_id="13", target_node_identity="id_6") if r["id"] == "google_ai" else None
            for r in rules
        ])
        self.set_score("id_14", "google_light", 1000)
        self.probes({"14:google_light": [[0, 1000]], "13:google_light": [[0, 1000]]})
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "failover")
        self.assertEqual(l["target"], "google_ai")
        self.assertEqual(l["from_id"], "13")
        self.assertEqual(l["to_id"], "14")
        self.assertIn("drift_out_of_pool google_ai 13->6", self.h.history())
        self.assertNotIn("13:google_light", self.probe_log())
        self.assertEqual(self.probe_log().count("14:google_light"), 2)

    def test_reconcile_plan_can_be_trimmed_at_priority_zero(self):
        self._policy_opts["extra"] = lambda p: p["global"].update({"max_active_targets": 4})
        self.write_policy()
        self.set_rules(lambda rules: [
            r.update(target_node_id="8", target_node_identity="id_9") if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("plan_trimmed reconcile docker_hub_pull max_active_targets=4", self.h.history())
        self.assertEqual(self.pending_files(), [])

    def test_observe_recommendation_runs_with_cooldown(self):
        self.modes = {t: "observe" for t in ("default", "ai_preserved", "gcloud_iap", "google_ai", "docker_hub_pull")}
        self.write_policy()
        self.probes({"11:default_full": [[1, 0]], "10:default_full": [[0, 1000]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        self.eval()
        self.assertIn("recommend default failover 11->10", self.h.history())
        self.assertEqual(self.probe_log().count("10:default_full"), 2)
        self.at(6200)
        self.eval()
        self.assertIn("recommend_cooldown default failover", self.h.history())
        self.assertNotIn("recommend_cooldown", self.h.events.read_text())
        self.assertIn("recommend default failover", self.h.events.read_text())
        self.assertEqual(self.probe_log().count("10:default_full"), 2)  # no fresh admission probes
        self.at(6700)
        self.eval()
        self.assertEqual(self.probe_log().count("10:default_full"), 4)  # cooldown 600s elapsed

    def test_empty_target_id_with_identity_reconciles_via_sentinel(self):
        self.set_rules(lambda rules: [
            r.update(target_node_id="", target_node_identity="id_10") if r["id"] == "ai_preserved" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["target"], l["from_id"], l["to_id"], l["to_ident"]),
                         ("reconcile", "ai_preserved", "-", "10", "id_10"))
        self.assertIn("drift_reconcile ai_preserved ->10", self.h.history())

    def test_legacy_truncated_identity_shadow_is_refreshed_not_failed_over(self):
        self.set_rules(lambda rules: [
            r.update(target_node_id="10", target_node_identity="a1b2c3d4") if r["id"] == "ai_preserved" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["target"], l["from_id"], l["to_id"], l["to_ident"]),
                         ("reconcile", "ai_preserved", "10", "10", "id_10"))
        self.assertIn("legacy_shadow", l["reason"])
        self.assertIn("drift_shadow_refresh ai_preserved 10", self.h.history())

    def test_missing_identity_shadow_is_filled(self):
        self.set_rules(lambda rules: [
            r.pop("target_node_identity", None) if r["id"] == "google_ai" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["target"], l["from_id"], l["to_id"], l["to_ident"]),
                         ("reconcile", "google_ai", "13", "13", "id_13"))
        self.assertIn("drift_identity_fill google_ai 13", self.h.history())

    def test_removed_node_triggers_immediate_failover(self):
        # ai_preserved points at id 14 but its identity is gone from the airport.
        self.set_rules(lambda rules: [
            r.update(target_node_id="14", target_node_identity="id_gone") if r["id"] == "ai_preserved" else None
            for r in rules
        ])
        self.set_score("id_10", "ai_light", 1100)
        self.set_score("id_11", "ai_light", 1000)  # loaded but slightly worse E after bonus
        self.probes({"10:ai_light": [[0, 1000]], "11:ai_light": [[0, 1000]]})
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "failover")
        self.assertEqual(l["target"], "ai_preserved")
        self.assertEqual(l["from_id"], "14")
        self.assertEqual(l["from_ident"], "id_14")  # live node actually served by id 14
        self.assertEqual(l["to_id"], "10")
        self.assertEqual(l["to_ident"], "id_10")
        self.assertIn("drift_removed ai_preserved id=14 identity=id_gone", self.h.history())
        # No recheck of the vanished live id was attempted.
        self.assertNotIn("14:ai_light", self.probe_log())
        self.assertEqual(self.probe_log().count("10:ai_light"), 2)

    def test_direct_or_disabled_or_non_native_targets_are_skipped(self):
        self.set_rules(lambda rules: [
            r.update(target_node_id="DIRECT") if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        self.set_rules(lambda rules: [
            r.update(enabled="0") if r["id"] == "google_ai" else None
            for r in rules
        ])
        self.set_rules(lambda rules: [
            r.update(source="custom", custom_b64="Zm9v") if r["id"] == "ai_preserved" else None
            for r in rules
        ])
        self.set_rules(lambda rules: [
            r.update(preset="ai") if r["id"] == "gcloud_iap" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(plan, [])
        hist = self.h.history()
        self.assertIn("target_direct docker_hub_pull", hist)
        self.assertIn("target_disabled google_ai", hist)
        self.assertIn("target_non_native ai_preserved", hist)
        self.assertIn("target_preset_drift gcloud_iap", hist)

    def test_boolean_true_enabled_rule_is_still_managed(self):
        self.set_rules(lambda rules: [
            r.update(enabled=True, target_node_id="8", target_node_identity="id_8")
            if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertNotIn("target_disabled docker_hub_pull", self.h.history())
        self.assertEqual(self.target_state("docker_hub_pull", "active_id"), "8")

    def test_boolean_false_enabled_rule_is_skipped(self):
        self.set_rules(lambda rules: [
            r.update(enabled=False) if r["id"] == "docker_hub_pull" else None
            for r in rules
        ])
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("target_disabled docker_hub_pull", self.h.history())
        self.assertIsNone(self.target_state("docker_hub_pull", "active_id"))

    def test_default_direct_is_skipped_without_plan(self):
        self.set_default("DIRECT", "")
        self.probes({"11:default_full": [[1, 0], [1, 0], [1, 0]]})
        self.eval()
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("target_direct default", self.h.history())
        self.assertEqual(self.pending_files(), [])

    def test_empty_default_node_falls_back_to_numeric_current(self):
        db = self.h.get_db()
        db["ss_basic_shunt_default_node"] = ""
        db["ss_basic_shunt_default_node_identity"] = ""
        db["fss_node_current"] = "11"
        db["fss_node_current_identity"] = "id_11"
        self.h.set_db(db)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertEqual(self.target_state("default", "active_id"), "11")
        self.assertEqual(self.target_state("default", "active_identity"), "id_11")

    def test_observe_mode_never_emits_plan_or_pending(self):
        self.modes = {t: "observe" for t in ("default", "ai_preserved", "gcloud_iap", "google_ai", "docker_hub_pull")}
        self.write_policy()
        self.probes({"11:default_full": [[1, 0], [1, 0], [1, 0]]})
        self.eval()
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertEqual(self.pending_files(), [])
        self.assertIn("recommend default failover 11->10", self.h.history())



class GCloudSharedPoolTests(PolicyEvalBase):
    modes = {"gcloud_iap": "auto", "default": "off", "ai_preserved": "off",
             "google_ai": "off", "docker_hub_pull": "off"}

    def fail_current(self, calls=3):
        self.probes({
            "19:iap_full": [[1, 0]] * calls,
            "14:iap_full": [[0, 1000]],
            "8:iap_full": [[0, 900]],
            "10:iap_full": [[0, 1000]],
            "11:iap_full": [[0, 1000]],
        })

    def test_shared_region_pool_low_rate_quality_ranking(self):
        # Shared pool = union of other proxy rules' pools: JP/US/TW/SG; DE, HK
        # and VLESS are not Tier-1 candidates for gcloud_iap.
        self.set_score("id_13", "iap_full", 1800)  # 0.5x loaded -> E=1498
        self.set_score("id_14", "iap_full", 1400)  # 0.1x -> E=1099
        self.set_score("id_10", "iap_full", 1600)  # 0.3x -> E=1368
        self.set_score("id_8", "iap_full", 1200)   # 1.0x -> E=1320
        self.set_score("id_15", "iap_full", 2000)  # 0x -> E=1500
        self.set_score("id_18", "iap_full", 500)   # DE, outside shared pool
        self.set_score("id_6", "iap_full", 500)    # HK denied / 5x
        self.set_score("id_7", "iap_full", 500)    # SG 2.0x -> Tier 2 only
        self.set_score("id_20", "iap_full", 500)   # VLESS, not probeable
        self.fail_current()
        self.at(6000)
        first = self.eval()
        self.assertEqual(first, [])
        self.assertEqual(self.target_state("gcloud_iap", "fail_streak"), "1")
        self.at(6100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "failover")
        self.assertEqual(l["target"], "gcloud_iap")
        self.assertEqual(l["from_id"], "19")
        self.assertEqual(l["to_id"], "14")
        self.assertEqual(l["to_ident"], "id_14")
        self.assertEqual(l["to_loaded"], "0")
        log = self.probe_log()
        self.assertEqual(log.count("14:iap_full"), 2)  # admission passes
        self.assertEqual(log.count("19:iap_full"), 3)  # 2 fails + recheck
        for excluded in ("18:iap_full", "6:iap_full", "20:iap_full", "13:iap_full", "8:iap_full"):
            self.assertNotIn(excluded, log)

    def test_failed_admission_quarantines_candidate_then_tries_next(self):
        self.set_score("id_14", "iap_full", 1400)
        self.set_score("id_8", "iap_full", 1200)
        self.set_score("id_10", "iap_full", 1600)
        self.probes({
            "19:iap_full": [[1, 0]] * 4,
            "14:iap_full": [[1, 0]] * 2,
            "8:iap_full": [[0, 900]],
        })
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "8")
        log = self.probe_log()
        self.assertEqual(log.count("14:iap_full"), 1)  # failed the first admission pass
        self.assertEqual(log.count("8:iap_full"), 2)
        self.assertEqual(self.node_state("id_14", "quarantine_until"), str(6100 + 1800))

    def test_loaded_bonus_prefers_already_loaded_node(self):
        self.h.write_xray(xray_config({"11": 26334, "19": 26337}))
        self.set_score("id_8", "iap_full", 1100)   # unloaded 1.0x -> E=1210
        self.set_score("id_11", "iap_full", 1200)  # loaded 1.0x -> E=1188
        self.probes({"19:iap_full": [[1, 0]], "11:iap_full": [[0, 1200]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "11")
        self.assertEqual(plan[0]["to_loaded"], "1")
        self.assertNotIn("8:iap_full", self.probe_log())

    def test_stale_score_is_not_used_for_ranking(self):
        self.set_score("id_14", "iap_full", 100, epoch=50000 - 10801)  # stale
        self.set_score("id_10", "iap_full", 1000, epoch=50000)        # fresh E=855
        self.set_score("id_13", "iap_full", 1300, epoch=50000)        # fresh loaded E=1082
        self.probes({
            "19:iap_full": [[1, 0]] * 4,
            "10:iap_full": [[0, 1000]],
            "14:iap_full": [[0, 100]],
        })
        self.at(50000)
        self.eval()
        self.at(50100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertNotIn("14:iap_full", self.probe_log())

    def test_score_ttl_boundary_is_still_fresh(self):
        self.set_score("id_15", "iap_full", 100, epoch=60000 - 10800)
        self.probes({"19:iap_full": [[1, 0]] * 4, "15:iap_full": [[0, 100]]})
        self.at(60000)
        self.eval()
        plan = self.eval()  # same uptime keeps age exactly at score_ttl_sec
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "15")

    def test_light_iap_head_pass_preserves_full_streaks(self):
        self._policy_opts["extra"] = lambda p: p["global"].update({"light_promote_on_slow": False})
        self.write_policy()
        self.probes({"19:iap_full": [[3, 16000]], "19:iap_head": [[0, 0]]})
        self.at(6000)
        self.assertEqual(self.eval(tick="full"), [])
        self.assertEqual(self.target_state("gcloud_iap", "slow_streak"), "1")
        self.at(6100)
        self.assertEqual(self.eval(tick="light"), [])
        self.assertEqual(self.target_state("gcloud_iap", "slow_streak"), "1")
        self.assertEqual(self.target_state("gcloud_iap", "healthy_ticks"), "0")
        self.assertIn("19:iap_head", self.probe_log())

    def test_light_tick_promotes_on_slow_and_blocks_non_failover_or_backoff_reset(self):
        # With light_promote_on_slow=true (default), slow_streak>=1 promotes light tick to full.
        self.probes({"19:iap_full": [[3, 16000]], "19:iap_head": [[0, 0]]})
        self.at(6000)
        self.assertEqual(self.eval(tick="full"), [])
        self.assertEqual(self.target_state("gcloud_iap", "slow_streak"), "1")
        self.at(6100)
        self.assertEqual(self.eval(tick="light"), [])
        self.assertEqual(self.target_state("gcloud_iap", "slow_streak"), "2")
        self.assertNotIn("19:iap_head", self.probe_log())

        # With light_promote_on_slow=false: light pass must NOT reset hard_streak/backoff_until
        # and must NOT fire upgrade/repatriate/night_migrate even when slow_streak>=3.
        self._policy_opts["extra"] = lambda p: p["global"].update({"light_promote_on_slow": False})
        self.write_policy()
        nd = self.h.state / "nodes" / "id_19"
        nd.mkdir(parents=True, exist_ok=True)
        (nd / "hard_streak").write_text("2\n")
        (nd / "backoff_until").write_text("99999\n")
        (self.h.state / "targets" / "gcloud_iap" / "slow_streak").write_text("3\n")
        self.probes({"19:iap_head": [[0, 0]], "13:iap_full": [[0, 1000]]})
        self.at(6200)
        self.assertEqual(self.eval(tick="light"), [])
        self.assertEqual(self.node_state("id_19", "hard_streak"), "2")
        self.assertEqual(self.node_state("id_19", "backoff_until"), "99999")
        self.assertNotIn("13:iap_full", self.probe_log())

    def test_light_iap_head_failures_trigger_failover(self):
        self.probes({
            "19:iap_head": [[1, 0]],
            "19:iap_full": [[1, 0]],
            "13:iap_full": [[0, 1000]],
            "10:iap_full": [[0, 1000]],
        })
        self.at(6000)
        self.assertEqual(self.eval(tick="light"), [])
        self.assertEqual(self.target_state("gcloud_iap", "fail_streak"), "1")
        self.at(6100)
        plan = self.eval(tick="light")
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["action"], "failover")
        self.assertEqual(plan[0]["to_id"], "13")  # loaded candidate wins unknown-score tie
        self.assertEqual(self.probe_log().count("19:iap_head"), 2)

    def test_no_healthy_alternate_keeps_current(self):
        self.probes({
            "19:iap_full": [[1, 0]] * 4,
            "10:iap_full": [[1, 0]],
            "11:iap_full": [[1, 0]],
            "8:iap_full": [[1, 0]],
            "9:iap_full": [[1, 0]],
            "13:iap_full": [[1, 0]],
            "14:iap_full": [[1, 0]],
            "15:iap_full": [[1, 0]],
            "16:iap_full": [[1, 0]],
            "17:iap_full": [[1, 0]],
            "7:iap_full": [[1, 0]],
        })
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("no_healthy_alternate gcloud_iap failover", self.h.history())
        # Non-night_migrate no_healthy_alternate stays in persistent events.log.
        self.assertIn("no_healthy_alternate gcloud_iap failover", self.h.events.read_text())


class NightMigrationTests(PolicyEvalBase):
    modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "off",
             "google_ai": "off", "docker_hub_pull": "off"}

    def test_night_window_low_rate_migration_and_cooldown(self):
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]]})
        self.at(6000, hour="03", minute="00")
        self.assertEqual(self.eval(), [])  # healthy_ticks=1 < 2
        self.assertEqual(self.target_state("default", "healthy_ticks"), "1")
        self.at(6300, hour="03", minute="05")
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "night_migrate")
        self.assertEqual(l["priority"], "4")
        self.assertEqual(l["target"], "default")
        self.assertEqual(l["from_id"], "11")
        self.assertEqual(l["to_id"], "10")
        self.assertIn("night_rate=1.0->0.3", l["reason"])
        self.assertEqual(l["score_cand"], "800")
        self.assertEqual(l["score_cur"], "1000")
        self.assertEqual(self.probe_log().count("10:default_full"), 2)  # admitted twice

        # Apply; pending finalizes, records night cooldown + old node cooling.
        self.apply_plan(plan)
        self.at(6600, hour="03", minute="10")
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "active_id"), "10")
        self.assertEqual(self.target_state("default", "night_last_switch"), "6300")
        self.assertEqual(self.target_state("default", "last_switch"), "6300")
        self.assertEqual(self.node_state("id_11", "cooldown_until"), str(6300 + 1800))
        self.assertIn("committed night_migrate default 11->10", self.h.history())
        events = self.h.events.read_text()
        self.assertIn("committed night_migrate default 11->10", events)

        # Cooldown blocks another night migration even after dwell.
        self.at(6300 + 24000, hour="03", minute="15")
        plan2 = self.eval()
        self.assertEqual(plan2, [])
        self.assertIn("skip_marginal default 11 rate_not_lower", self.h.history())
        self.assertIn("no_healthy_alternate default night_migrate", self.h.history())
        # Repeating night_migrate no-candidate lines stay out of events.log.
        self.assertNotIn("no_healthy_alternate default night_migrate", self.h.events.read_text())
        # rate-drop is structural: candidate never entered admission probes
        self.assertEqual(self.probe_log().count("11:default_full"), 3)

    def test_outside_window_and_end_boundary_never_migrate(self):
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]]})
        self.at(6000, hour="12", minute="00")
        self.eval()
        self.at(6300, hour="12", minute="05")
        self.assertEqual(self.eval(), [])
        self.at(6600, hour="05", minute="00")
        self.assertEqual(self.eval(), [])
        self.assertNotIn("night_migrate", self.h.history())

    def test_marginal_gain_candidate_skipped_without_quarantine(self):
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 1200]]})
        self.at(6000, hour="02", minute="30")
        self.eval()
        self.at(6300, hour="02", minute="35")
        plan = self.eval()
        self.assertEqual(plan, [])
        hist = self.h.history()
        self.assertIn("skip_marginal default 10 cand=1026 cur=990", hist)
        self.assertIsNone(self.node_state("id_10", "quarantine_until"))
        self.assertEqual(self.probe_log().count("10:default_full"), 2)

    def test_unhealthy_current_does_not_migrate(self):
        self.probes({"11:default_full": [[0, 1000], [1, 0]], "10:default_full": [[0, 800]]})
        self.at(6000, hour="03", minute="00")
        self.eval()
        self.at(6300, hour="03", minute="05")
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertEqual(self.target_state("default", "healthy_ticks"), "0")
        self.assertNotIn("recommend default night_migrate", self.h.history())

    def test_gcloud_iap_night_migrates_from_de_into_shared_low_rate_pool(self):
        self.modes = {"gcloud_iap": "auto", "default": "off", "ai_preserved": "off",
                      "google_ai": "off", "docker_hub_pull": "off"}
        self.write_policy()
        self.set_score("id_10", "iap_full", 900)   # JP 0.3x -> E=769 (best)
        self.set_score("id_13", "iap_full", 1300)  # US 0.5x loaded -> E=1082
        self.probes({"19:iap_full": [[0, 1500]], "10:iap_full": [[0, 1000]]})
        self.at(6000, hour="03", minute="00")
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("gcloud_iap", "healthy_ticks"), "1")
        self.at(6300, hour="03", minute="05")
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual(l["action"], "night_migrate")
        self.assertEqual(l["target"], "gcloud_iap")
        self.assertEqual((l["from_id"], l["to_id"]), ("19", "10"))
        self.assertIn("night_rate=1.2->0.3", l["reason"])
        self.assertEqual(self.probe_log().count("10:iap_full"), 2)

    def test_night_cooldown_boundary_blocks_until_exact_expiry(self):
        td = self.h.state / "targets" / "default"
        td.mkdir(parents=True, exist_ok=True)
        (td / "healthy_ticks").write_text("5\n")
        (td / "last_switch").write_text("0\n")
        (td / "night_last_switch").write_text("5900\n")
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]]})
        boundary = 5900 + 21600
        self.at(boundary - 1, hour="03", minute="00")
        self.assertEqual(self.eval(), [])
        self.assertNotIn("recommend default night_migrate", self.h.history())
        self.at(boundary, hour="03", minute="00")
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")

    def test_night_never_picks_fallback_region_even_if_cheaper(self):
        nodes = NODES + [{"id": "21", "identity": "id_21",
                          "name": "TW-A-ANYTLS-0.5倍率", "protocol": "anytls"}]
        self.h.env["MOCK_NODES_JSON"] = json.dumps(nodes, ensure_ascii=False)
        self.set_score("id_21", "default_full", 500)  # TW 0.5x would be far cheaper but is Tier 2
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]], "21:default_full": [[0, 500]]})
        self.at(6000, hour="03", minute="00")
        self.eval()
        self.at(6300, hour="03", minute="05")
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertNotIn("21:default_full", self.probe_log())

    def test_night_migration_disabled_in_policy(self):
        self._policy_opts["extra"] = lambda p: p["night_migrate"].update({"enabled": False})
        self.write_policy()
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]]})
        self.at(6000, hour="03", minute="00")
        self.eval()
        self.at(6300, hour="03", minute="05")
        self.assertEqual(self.eval(), [])
        self.assertNotIn("night_migrate", self.h.history())

    def test_night_recheck_cancels_when_current_fails_then(self):
        self.probes({"11:default_full": [[0, 1000], [0, 1000], [1, 0]], "10:default_full": [[0, 800]]})
        self.at(6000, hour="03", minute="00")
        self.eval()
        self.at(6300, hour="03", minute="05")
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("night_cancelled default current_not_healthy rc=1", self.h.history())

    def test_dwell_and_night_cooldown_guards(self):
        (self.h.state / "targets" / "default").mkdir(parents=True, exist_ok=True)
        self.probes({"11:default_full": [[0, 1000]], "10:default_full": [[0, 800]]})
        # recent switch -> dwell guard blocks
        (self.h.state / "targets" / "default" / "last_switch").write_text("5900\n")
        (self.h.state / "targets" / "default" / "healthy_ticks").write_text("5\n")
        self.at(6000, hour="03", minute="00")
        self.assertEqual(self.eval(), [])
        # dwell satisfied but night cooldown active
        (self.h.state / "targets" / "default" / "last_switch").write_text("0\n")
        (self.h.state / "targets" / "default" / "night_last_switch").write_text("5900\n")
        self.assertEqual(self.eval(), [])
        self.assertNotIn("recommend default night_migrate", self.h.history())


class FailoverTests(PolicyEvalBase):
    modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "off",
             "google_ai": "off", "docker_hub_pull": "off"}

    def test_failover_two_rounds_admission_recheck_and_finalize(self):
        self.probes({"11:default_full": [[1, 0]], "10:default_full": [[0, 1200]]})
        self.at(6000)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "fail_streak"), "1")
        self.at(6100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["priority"], l["target"]), ("failover", "1", "default"))
        self.assertEqual((l["from_id"], l["to_id"], l["to_ident"]), ("11", "10", "id_10"))
        self.assertEqual(l["score_cand"], "1200")
        self.assertEqual(l["score_cur"], "0")
        self.assertIn("fail_streak=2", l["reason"])
        log = self.probe_log()
        self.assertEqual(log.count("10:default_full"), 2)
        self.assertEqual(log.count("11:default_full"), 3)  # 2 failures + recheck

        self.apply_plan(plan)
        self.at(6400)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "active_id"), "10")
        self.assertEqual(self.target_state("default", "last_switch"), "6100")
        self.assertEqual(self.target_state("default", "switched_from"), "11")
        self.assertEqual(self.target_state("default", "emergency_auto"), "0")
        self.assertEqual(self.node_state("id_11", "quarantine_until"), str(6100 + 1800))
        self.assertIn("committed failover default 11->10", self.h.history())

    def test_stale_pending_is_discarded_without_state_change(self):
        td = self.h.state / "targets" / "default"
        td.mkdir(parents=True, exist_ok=True)
        (td / "pending").write_text("failover\t11\tid_11\t10\tid_10\t0\t6000\treason\n")
        self.probes({"11:default_full": [[0, 1000]]})
        self.at(6000)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("commit_skipped failover default pending_stale", self.h.history())
        self.assertFalse((td / "pending").exists())
        self.assertFalse((td / "last_switch").exists())
        self.assertIsNone(self.node_state("id_11", "quarantine_until"))
        self.assertEqual(self.target_state("default", "active_id"), "11")

    def test_recheck_rc2_cancels_failover(self):
        self.probes({"11:default_full": [[1, 0], [1, 0], [2, 0]], "10:default_full": [[0, 1200]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("recheck_skipped default 11", self.h.history())
        self.assertEqual(self.target_state("default", "fail_streak"), "2")

    def test_candidate_admission_rc2_skips_without_quarantine(self):
        self.probes({"11:default_full": [[1, 0]], "10:default_full": [[2, 0]],
                     "9:default_full": [[2, 0]], "8:default_full": [[2, 0]],
                     "4:default_full": [[2, 0]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(plan, [])
        hist = self.h.history()
        self.assertIn("skipped_probe default admit 10", hist)
        self.assertIn("skipped_probe default admit 9", hist)
        self.assertIsNone(self.node_state("id_10", "quarantine_until"))
        self.assertIsNone(self.node_state("id_9", "quarantine_until"))

    def test_candidate_admission_rc2_tries_next_candidate(self):
        self.probes({"11:default_full": [[1, 0]], "10:default_full": [[2, 0]], "9:default_full": [[0, 1000]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "9")  # loaded TW 1.1x (Tier 2) before JP-TEST (Tier 3)
        self.assertIn("skipped_probe default admit 10", self.h.history())
        self.assertEqual(self.probe_log().count("9:default_full"), 2)
        self.assertIsNone(self.node_state("id_10", "quarantine_until"))

    def test_recheck_recovered_cancels_failover(self):
        self.probes({"11:default_full": [[1, 0], [1, 0], [0, 1000]], "10:default_full": [[0, 1200]]})
        self.at(6000)
        self.eval()
        self.at(6100)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertEqual(self.target_state("default", "fail_streak"), "0")
        self.assertEqual(self.target_state("default", "slow_streak"), "0")
        self.assertIn("recheck_recovered default 11", self.h.history())
        self.assertEqual(self.pending_files(), [])

    def test_resource_skip_preserves_streaks(self):
        self.probes({"11:default_full": [[1, 0], [2, 0], [1, 0]], "10:default_full": [[0, 1200]]})
        self.at(6000)
        self.eval()
        self.assertEqual(self.target_state("default", "fail_streak"), "1")
        self.at(6100)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "fail_streak"), "1")
        self.at(6200)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")

    def test_failover_cooldown_and_quarantine_tier2_emergency(self):
        self.set_default("10", "id_10")
        td = self.h.state / "targets" / "default"
        td.mkdir(parents=True, exist_ok=True)
        (td / "active_id").write_text("10\n")
        (td / "active_identity").write_text("id_10\n")
        (td / "last_switch").write_text("6000\n")
        (self.h.state / "nodes" / "id_11").mkdir(parents=True, exist_ok=True)
        (self.h.state / "nodes" / "id_11" / "quarantine_until").write_text("7800\n")
        self.probes({"10:default_full": [[1, 0]], "9:default_full": [[0, 1000]], "4:default_full": [[0, 1000]]})
        self.at(6300)
        self.assertEqual(self.eval(), [])  # within 600s failover cooldown
        self.at(6600)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["action"], "failover")
        self.assertEqual(plan[0]["from_id"], "10")
        self.assertEqual(plan[0]["to_id"], "9")  # loaded TW 1.1x (Tier 2) outranks JP-TEST (Tier 3)
        self.assertNotIn("11:default_full", self.probe_log())
        self.assertNotIn("4:default_full", self.probe_log())
        self.apply_plan(plan)
        self.at(6700)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "emergency_auto"), "1")
        self.assertEqual(self.target_state("default", "emergency_since"), "6600")
        self.assertEqual(self.node_state("id_10", "quarantine_until"), str(6600 + 1800))

    def test_failover_reaches_tier3_only_after_tier2_blocked(self):
        self.set_default("10", "id_10")
        for ident in ("id_11", "id_8", "id_9"):
            d = self.h.state / "nodes" / ident
            d.mkdir(parents=True, exist_ok=True)
            (d / "quarantine_until").write_text("7800\n")
        self.probes({"10:default_full": [[1, 0]], "4:default_full": [[0, 1000]]})
        self.at(6000)
        self.eval()
        self.at(6600)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "4")  # JP TEST 2.0x (Tier 3) when JP/TW normal blocked

    def test_quarantined_candidate_requires_three_passes_and_probation_expires(self):
        (self.h.state / "nodes" / "id_10").mkdir(parents=True, exist_ok=True)
        (self.h.state / "nodes" / "id_10" / "quarantine_until").write_text("5000\n")
        self.probes({"11:default_full": [[1, 0]], "10:default_full": [[0, 1200]]})
        self.at(6000)
        self.eval()
        self.at(6100)  # within 7200s probation window -> 3 passes, cleared immediately upon admission
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertEqual(self.probe_log().count("10:default_full"), 3)
        self.assertEqual(self.node_state("id_10", "quarantine_until"), "0")
        # Also verify stale quarantine past probation window (now > quntil + 7200) resets to 2 passes.
        (self.h.state / "nodes" / "id_10" / "quarantine_until").write_text("5000\n")
        (self.h.state / "targets" / "default" / "pending").unlink(missing_ok=True)
        (self.h.root / "probe.log").unlink(missing_ok=True)
        self.at(12201)
        plan2 = self.eval()
        self.assertEqual(len(plan2), 1, plan2)
        self.assertEqual(self.probe_log().count("10:default_full"), 2)
        self.assertEqual(self.node_state("id_10", "quarantine_until"), "0")

    def test_backoff_thresholds_2h_6h_12h_without_alternates(self):
        only = json.dumps([NODES[10]], ensure_ascii=False)
        self.h.env["MOCK_NODES_JSON"] = only
        self.h.write_xray(xray_config({"11": 26334}))
        self.probes({"11:default_full": [[1, 0]]})
        self.at(6000)
        self.eval()
        self.assertIsNone(self.node_state("id_11", "backoff_until"))
        self.at(6600)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "fail_streak"), "2")
        self.assertEqual(self.node_state("id_11", "backoff_until"), str(6600 + 7200))
        self.assertEqual(self.node_state("id_11", "hard_streak"), "2")
        self.at(14000)
        self.eval()
        self.assertEqual(self.node_state("id_11", "backoff_until"), str(14000 + 21600))
        self.at(36000)
        self.eval()
        self.assertEqual(self.node_state("id_11", "backoff_until"), str(36000 + 43200))
        self.assertIn("no_healthy_alternate default failover", self.h.history())



class UpgradeTests(PolicyEvalBase):
    modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "off",
             "google_ai": "off", "docker_hub_pull": "off"}

    def test_three_slow_rounds_upgrade_with_esc_gain_and_finalize(self):
        self.probes({"11:default_full": [[3, 1600]], "10:default_full": [[0, 900]]})
        self.at(6000)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "slow_streak"), "1")
        self.at(6060)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "slow_streak"), "2")
        self.at(6120)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["priority"], l["target"]), ("upgrade", "3", "default"))
        self.assertEqual((l["from_id"], l["to_id"]), ("11", "10"))
        self.assertEqual(l["score_cand"], "900")
        self.assertEqual(l["score_cur"], "1600")
        self.assertIn("slow_streak=3", l["reason"])
        self.assertEqual(self.probe_log().count("10:default_full"), 2)

        self.apply_plan(plan)
        self.at(6300)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "active_id"), "10")
        self.assertEqual(self.target_state("default", "last_switch"), "6120")
        self.assertEqual(self.node_state("id_11", "cooldown_until"), str(6120 + 1800))
        self.assertIn("committed upgrade default 11->10", self.h.history())

    def test_marginal_candidate_is_skipped_without_quarantine(self):
        self.probes({"11:default_full": [[3, 1600]], "10:default_full": [[0, 1300]],
                     "9:default_full": [[0, 1500]], "8:default_full": [[0, 1500]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            self.assertEqual(self.eval(), [])
        self.assertIn("skip_marginal default 10 cand=1300 cur=1600 need=25%", self.h.history())
        self.assertIsNone(self.node_state("id_10", "quarantine_until"))
        self.assertEqual(self.probe_log().count("10:default_full"), 2)
        self.assertEqual(self.probe_log().count("11:default_full"), 3)
        self.assertEqual(self.pending_files(), [])

    def test_healthy_probe_resets_slow_streak(self):
        self.probes({"11:default_full": [[3, 1600], [0, 1000], [3, 1600]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "slow_streak"), "1")
        self.assertNotIn("skip_marginal", self.h.history())

    def test_unloaded_candidate_respects_restart_cooldown_loaded_exempt(self):
        (self.h.state / "last_anytls_restart_switch").write_text("5700\n")
        self.probes({"11:default_full": [[3, 1600]], "10:default_full": [[0, 900]],
                     "9:default_full": [[0, 1500]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            self.assertEqual(self.eval(), [])
        self.assertIn("skip_restart_cooldown default 10", self.h.history())
        self.assertNotIn("10:default_full", self.probe_log())
        self.assertEqual(self.target_state("default", "slow_streak"), "3")
        # Once node 10 is already loaded in xray, the restart cooldown does not apply.
        self.h.write_xray(xray_config({"11": 26334, "10": 26350}))
        self.at(6180)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["action"], "upgrade")
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertEqual(plan[0]["to_loaded"], "1")

    def test_upgrade_recheck_recovered_decrements_slow_streak(self):
        self.probes({"11:default_full": [[3, 1600], [3, 1600], [3, 1600], [0, 1000]],
                     "10:default_full": [[0, 900]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("recheck_recovered default 11", self.h.history())
        self.assertEqual(self.target_state("default", "slow_streak"), "2")
        self.assertEqual(self.target_state("default", "healthy_ticks"), "0")

    def test_upgrade_recheck_hard_failure_proceeds(self):
        self.probes({"11:default_full": [[3, 1600], [3, 1600], [3, 1600], [1, 0]],
                     "10:default_full": [[0, 900]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertEqual(plan[0]["score_cur"], "1600")
        self.assertIn(";recheck_rc1", plan[0]["reason"])

    def test_upgrade_recheck_marginal_continues_to_next_candidate(self):
        self.probes({"11:default_full": [[3, 1600], [3, 1600], [3, 1600], [3, 1000]],
                     "10:default_full": [[0, 900]], "9:default_full": [[0, 500]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertIn("skip_marginal default 10 recheck cand=900 cur=1000", self.h.history())
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "9")

    def test_upgrade_cooldown_after_recent_switch(self):
        td = self.h.state / "targets" / "default"
        td.mkdir(parents=True, exist_ok=True)
        (td / "slow_streak").write_text("3\n")
        (td / "last_switch").write_text("5900\n")
        self.probes({"11:default_full": [[3, 1600]], "10:default_full": [[0, 900]]})
        self.at(6000)
        self.assertEqual(self.eval(), [])
        self.assertEqual(self.target_state("default", "slow_streak"), "4")
        self.assertNotIn("10:default_full", self.probe_log())

    def test_calc_e_esc_escapes_03x_and_blocks_jitter_and_memory_falls_through_to_loaded_tw(self):
        # 10 (JP 0.3x loaded) @ 150 KiB/s (14250) -> 11 (JP 1.0x unloaded) @ 350 KiB/s (7131) escapes!
        self.h.write_xray(xray_config({"10": 26350, "9": 26336}))
        self.set_default("10", "id_10")
        self.probes({"10:default_full": [[3, 14250]], "11:default_full": [[0, 7131]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "11")

        # Jitter 220 (10252) -> 300 (8011) (+21.9% < 25%) blocked; TW 9 (+24.3% < 30%) blocked.
        (self.h.state / "targets" / "default" / "pending").unlink(missing_ok=True)
        (self.h.state / "targets" / "default" / "slow_streak").write_text("2\n")
        (self.h.root / "probe.log").unlink(missing_ok=True)
        self.probes({"10:default_full": [[3, 10252]], "11:default_full": [[0, 8011]],
                     "9:default_full": [[0, 8011]], "8:default_full": [[0, 8011]]})
        self.at(6200)
        self.assertEqual(self.eval(), [])
        self.assertIn("skip_marginal default 11 cand=8011 cur=10252 need=25%", self.h.history())
        self.assertIn("skip_marginal default 9 cand=7762 cur=10252 need=30%", self.h.history())

        # MemAvailable = 55000 kB (< 64 MiB): skips unloaded 11 without probing, falls through to loaded TW 9 and sets emergency_auto=1!
        self.h.meminfo.write_text("MemAvailable:   55000 kB\n")
        (self.h.state / "targets" / "default" / "slow_streak").write_text("2\n")
        (self.h.root / "probe.log").unlink(missing_ok=True)
        self.probes({"10:default_full": [[3, 14250]], "11:default_full": [[0, 4000]], "9:default_full": [[0, 4069]]})
        self.at(6300)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual(plan[0]["to_id"], "9")
        self.assertEqual(plan[0]["to_loaded"], "1")
        self.assertNotIn("11:default_full", self.probe_log())
        self.assertIn("skip_unloaded_memory default 11", self.h.history())
        self.apply_plan(plan)
        self.at(6400)
        self.eval()
        self.assertEqual(self.target_state("default", "emergency_auto"), "1")
        self.assertEqual(self.target_state("default", "emergency_since"), "6300")


class RepatriateTests(PolicyEvalBase):
    modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "off",
             "google_ai": "off", "docker_hub_pull": "off"}

    def setUp(self):
        super().setUp()
        self.h.write_xray(xray_config({"8": 26338, "11": 26334}))
        self.set_default("8", "id_8")
        self.set_score("id_10", "default_full", 900)
        self.set_score("id_11", "default_full", 1000)
        self.probes({"8:default_full": [[0, 1000]], "10:default_full": [[0, 1000]], "11:default_full": [[0, 1000]]})
        td = self.h.state / "targets" / "default"
        td.mkdir(parents=True, exist_ok=True)
        (td / "emergency_auto").write_text("1\n")
        (td / "emergency_since").write_text("6000\n")

    def test_repatriate_after_3600s_with_three_admission_passes(self):
        self.at(9000)
        self.assertEqual(self.eval(), [])
        self.assertNotIn("recommend default repatriate", self.h.history())
        # Manual/legacy choice (emergency_auto=0) is never repatriated.
        (self.h.state / "targets" / "default" / "emergency_auto").write_text("0\n")
        self.at(9600)
        self.assertEqual(self.eval(), [])
        # Automatic emergency entry -> repatriate back to JP Tier 1 after 3600s.
        (self.h.state / "targets" / "default" / "emergency_auto").write_text("1\n")
        self.at(9600)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        l = plan[0]
        self.assertEqual((l["action"], l["priority"], l["target"]), ("repatriate", "2", "default"))
        self.assertEqual((l["from_id"], l["to_id"], l["to_ident"]), ("8", "10", "id_10"))
        self.assertIn("emergency_since=6000", l["reason"])
        self.assertEqual(self.probe_log().count("10:default_full"), 3)
        self.assertEqual(self.probe_log().count("8:default_full"), 4)  # 3 active checks + recheck
        self.assertNotIn("11:default_full", self.probe_log())
        self.apply_plan(plan)
        self.at(9700)
        self.assertEqual(self.eval(), [])
        self.assertIn("committed repatriate default 8->10", self.h.history())
        self.assertEqual(self.target_state("default", "active_id"), "10")
        self.assertEqual(self.target_state("default", "emergency_auto"), "0")
        self.assertEqual(self.target_state("default", "emergency_since"), "0")
        self.assertEqual(self.target_state("default", "last_repatriate_epoch"), "9600")

    def test_repatriate_healthy_margin_retry_cooldown_fallthrough_and_bounce_backoff(self):
        # 10 (9000 > 80% of 10500 = 8400) and 11 (9000) fail repatriate margin gate;
        # emergency node 8 is degraded (slow_streak=3, score 11000 so 9000 fails 25% gain on both 10 and loaded 11)
        # -> repatriate fails, sets retry cooldown, and FALLS THROUGH to upgrade onto loaded TW 9 (1000)!
        self.h.write_xray(xray_config({"8": 26338, "9": 26336, "11": 26334}))
        (self.h.state / "targets" / "default" / "slow_streak").write_text("3\n")
        self.probes({"8:default_full": [[3, 11000]], "10:default_full": [[0, 9000]],
                     "11:default_full": [[0, 9000]], "9:default_full": [[0, 1000]]})
        self.at(9600)
        plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual((plan[0]["action"], plan[0]["to_id"]), ("upgrade", "9"))
        self.assertIn("repatriate score=9000 max=10500 pct=80%", self.h.history())
        self.assertEqual(self.target_state("default", "repatriate_last_attempt"), "9600")
        self.assertNotIn("no_healthy_alternate default repatriate", self.h.events.read_text())

        # Bounce backoff: if target re-enters emergency within 7200s of last_repatriate_epoch,
        # effective repatriate_after_sec doubles (3600 -> 7200 -> 10800).
        td = self.h.state / "targets" / "default"
        (td / "pending").write_text("failover\t10\tid_10\t8\tid_8\t1\t10000\tfail_streak=2\n")
        (td / "last_repatriate_epoch").write_text("8000\n")
        self.set_default("8", "id_8")
        self.at(10100)
        self.eval()
        self.assertEqual(self.target_state("default", "repatriate_eff_after"), "7200")

    def test_repatriate_slow_failed_admit_stays_in_history_only_while_hard_persists(self):
        self.probes({"8:default_full": [[0, 3000]], "10:default_full": [[3, 60000]],
                     "11:default_full": [[1, 0]]})
        self.at(9600)
        plan = self.eval()
        self.assertEqual(plan, [])
        history = self.h.history()
        events_text = self.h.events.read_text() if self.h.events.exists() else ""
        self.assertIn("failed_admit default 10 rc=3 repatriate", history)
        self.assertNotIn("failed_admit default 10 rc=3 repatriate", events_text)
        self.assertEqual(
            (self.h.state / "nodes" / "id_10" / "quarantine_until").read_text().strip(),
            "11400",
        )
        self.assertIn("failed_admit default 11 rc=1 repatriate", history)
        self.assertIn("failed_admit default 11 rc=1 repatriate", events_text)
        self.assertEqual(
            (self.h.state / "nodes" / "id_11" / "quarantine_until").read_text().strip(),
            "11400",
        )

    def test_current_already_tier1_is_not_repatriated(self):
        self.set_default("10", "id_10")
        self.at(9600)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertNotIn("recommend default repatriate", self.h.history())

    def test_manual_switch_clears_emergency_and_is_respected(self):
        self.at(6000)
        self.eval()  # baseline active 8
        (self.h.state / "targets" / "default" / "emergency_auto").write_text("1\n")
        (self.h.state / "targets" / "default" / "emergency_since").write_text("6000\n")
        self.set_default("11", "id_11")
        self.at(9600)
        plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("manual_switch default 8->11", self.h.history())
        self.assertEqual(self.target_state("default", "emergency_auto"), "0")
        self.assertEqual(self.target_state("default", "emergency_since"), "0")


class PlanMergeTests(PolicyEvalBase):
    modes = {"default": "auto", "docker_hub_pull": "auto", "ai_preserved": "off",
             "gcloud_iap": "off", "google_ai": "off"}

    def test_failover_and_upgrade_merge_into_one_sorted_plan(self):
        self.h.write_xray(xray_config({"11": 26334, "13": 26335, "9": 26336, "19": 26337, "8": 26338}))
        self.policy_mutate = lambda p: p["global"].update({"max_active_targets": 5})
        self.write_policy()
        self.probes({
            "11:default_full": [[1, 0], [2, 0], [1, 0], [1, 0]],
            "10:default_full": [[0, 1200]],
            "9:docker_light": [[3, 1600]],
            "8:docker_light": [[0, 800]],
        })
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(len(plan), 2, plan)
        self.assertEqual([p["action"] for p in plan], ["failover", "upgrade"])
        self.assertEqual([p["target"] for p in plan], ["default", "docker_hub_pull"])
        self.assertEqual(plan[0]["priority"], "1")
        self.assertEqual(plan[1]["priority"], "3")
        self.assertEqual(plan[0]["to_id"], "10")
        self.assertEqual(plan[1]["to_id"], "8")
        self.assertEqual(len(self.pending_files()), 2)
        self.assertEqual(self.target_state("default", "fail_streak"), "2")
        self.assertEqual(self.target_state("docker_hub_pull", "slow_streak"), "3")

    def test_max_unloaded_per_batch_trims_second_distinct_unloaded(self):
        self.policy_mutate = lambda p: p["global"].update({"max_active_targets": 8, "max_unloaded_per_batch": 1})
        self.write_policy()
        self.probes({
            "11:default_full": [[1, 0]],
            "10:default_full": [[0, 1200]],
            "9:docker_light": [[3, 1600]],
            "8:docker_light": [[0, 800]],
        })
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(len(plan), 1, plan)
        self.assertEqual((plan[0]["target"], plan[0]["to_id"]), ("default", "10"))
        self.assertIn("plan_trimmed upgrade docker_hub_pull max_unloaded_per_batch=1", self.h.history())

    def test_two_phase_eval_prioritizes_gcloud_failover_and_tried_not_starved(self):
        self.modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "auto",
                      "google_ai": "off", "docker_hub_pull": "off"}
        self.policy_mutate = lambda p: p["global"].update({"max_active_targets": 8, "max_unloaded_per_batch": 2})
        self.write_policy()
        self.h.meminfo.write_text("MemAvailable:   55000 kB\n")  # skips unloaded nodes at zero cost
        self.probes({
            "19:iap_full": [[1, 0]],
            "13:iap_full": [[0, 900]],
            "11:default_full": [[3, 14000]],
            "9:default_full": [[0, 4000]],
        })
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        # Both targets find loaded nodes despite low memory skipping unloaded candidates before incrementing `tried`.
        self.assertEqual([p["target"] for p in plan], ["gcloud_iap", "default"])
        self.assertEqual([p["to_id"] for p in plan], ["13", "9"])
        self.assertIn("probe default 11 default_full rc=3 score=14000", self.h.history())

    def test_unmanaged_enabled_rule_counts_toward_active_target_cap(self):
        db = self.h.get_db()
        rules = b64_decode(db["ss_basic_shunt_rules"])
        rules.append({"id": "user_rule", "source": "custom", "enabled": "1",
                      "target_node_id": "15", "target_node_identity": "id_15"})
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)
        self.policy_mutate = lambda p: p["global"].update({"max_active_targets": 5})
        self.write_policy()
        self.probes({"9:docker_light": [[3, 1600]], "8:docker_light": [[0, 800]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        # Managed set {10,19,13,9,11} + unmanaged 15 = 6 > 5; upgrading 9->8 stays 6 -> trimmed.
        self.assertEqual(plan, [])
        self.assertIn("plan_trimmed upgrade docker_hub_pull max_active_targets=5", self.h.history())

    def test_plan_trimmed_when_projected_targets_exceed_max(self):
        self.policy_mutate = lambda p: p["global"].update({"max_active_targets": 4})
        self.write_policy()
        self.probes({"9:docker_light": [[3, 1600]], "8:docker_light": [[0, 800]]})
        for now in (6000, 6060, 6120):
            self.at(now)
            plan = self.eval()
        self.assertEqual(plan, [])
        self.assertIn("plan_trimmed upgrade docker_hub_pull max_active_targets=4", self.h.history())
        self.assertEqual(self.pending_files(), [])


class CandidateScanTests(PolicyEvalBase):
    modes = {t: "auto" for t in ("default", "ai_preserved", "gcloud_iap", "google_ai", "docker_hub_pull")}

    def setUp(self):
        super().setUp()
        self._policy_opts["scan"] = True
        self.write_policy()
        (self.h.state / "last_candidate_scan").unlink(missing_ok=True)
        self.probes({})

    def test_one_candidate_per_interval_lightest_profile_and_cursor(self):
        self.at(6000)
        self.assertEqual(self.eval(tick="full"), [])
        log = self.probe_log()
        self.assertIn("8:docker_light", log)  # TW node, lightest profile for docker_hub_pull
        self.assertEqual(log.count("8:docker_light"), 1)
        self.assertFalse(self.probe_log().count("8:iap_full"))
        score_file = self.h.state / "nodes" / "id_8" / "score.docker_light"
        self.assertTrue(score_file.exists())
        self.assertEqual((self.h.state / "candidate_cursor").read_text().strip(), "8")

        # Same interval: no new candidate probe.
        self.assertEqual(self.eval(tick="full"), [])
        self.assertEqual(self.probe_log().count("8:docker_light"), 1)

        # Next interval: cursor moves forward, 8 already fresh -> next eligible US node 14.
        self.at(7300)
        self.assertEqual(self.eval(tick="full"), [])
        log = self.probe_log()
        self.assertEqual(log.count("14:google_light"), 1)
        self.assertIn("14:google_light", log)
        self.assertEqual(log.count("14:iap_full"), 0)
        self.assertEqual((self.h.state / "candidate_cursor").read_text().strip(), "14")

        # Light tick never scans.
        self.at(8600)
        self.assertEqual(self.eval(tick="light"), [])
        self.assertEqual(self.probe_log().count("14:google_light"), 1)
        self.assertIn("19:iap_head", self.probe_log())

        # Failing target suppresses background scanning.
        self.at(9900)
        self.probes({"11:default_full": [[1, 0]]})
        self.assertEqual(self.eval(tick="full"), [])
        self.assertEqual(self.probe_log().count("14:google_light"), 1)
        self.assertEqual(self.probe_log().count("15:google_light"), 0)

    def test_bulk_profiles_are_never_background_scanned(self):
        self.modes = {"default": "auto", "ai_preserved": "off", "gcloud_iap": "auto",
                      "google_ai": "off", "docker_hub_pull": "off"}
        self.write_policy()
        self.at(6000)
        self.assertEqual(self.eval(tick="full"), [])
        log = self.probe_log()
        self.assertNotIn("10:default_full", log)
        self.assertNotIn("8:iap_full", log)
        self.assertNotIn("14:iap_full", log)

    def test_low_memory_and_window_skip_scan(self):
        self.at(6000)
        self.h.meminfo.write_text("MemAvailable:   30000 kB\n")
        self.assertEqual(self.eval(tick="full"), [])
        self.assertNotIn("8:docker_light", self.probe_log())
        self.h.meminfo.write_text("MemAvailable:   81920 kB\n")
        self.at(7300)
        self.assertEqual(self.eval(tick="full"), [])
        self.assertEqual(self.probe_log().count("8:docker_light"), 1)


class LibTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.policy = self.root / "policy.json"
        shutil.copy(ROOT / "policy.json", self.policy)

    def sh(self, code, hour="12", minute="01", tick=None):
        env = dict(
            os.environ,
            SG_STATE=str(self.root / "state"),
            SG_POLICY=str(self.policy),
            SG_PATH=BASE_PATH,
            SG_HOUR=hour,
            SG_MINUTE=minute,
        )
        if tick is not None:
            env["SG_TICK"] = tick
        return subprocess.run(["/bin/sh", "-c", f'. "{ROOT}/lib.sh"; {code}'], env=env, capture_output=True, text=True)

    def test_night_window_boundaries(self):
        cases = [("01", "59", 1), ("02", "00", 0), ("04", "59", 0), ("05", "00", 1)]
        for hh, mm, expected in cases:
            with self.subTest(hh=hh, mm=mm):
                r = self.sh("sg_in_night_window", hour=hh, minute=mm)
                self.assertEqual(r.returncode, expected, r.stderr)

    def test_tick_class_mixed_schedule_and_override(self):
        for mm, expected in [("01", "full"), ("06", "light"), ("11", "full"),
                             ("16", "light"), ("51", "full"), ("56", "light")]:
            with self.subTest(mm=mm):
                r = self.sh("sg_tick_class", minute=mm)
                self.assertEqual(r.stdout.strip(), expected)
        self.assertEqual(self.sh("sg_tick_class", minute="06", tick="full").stdout.strip(), "full")

    def test_full_first_false_flips_full_and_light_classes(self):
        data = json.loads(self.policy.read_text())
        data["schedule"]["full_first"] = False
        self.policy.write_text(json.dumps(data))
        self.assertEqual(self.sh("sg_tick_class", minute="01").stdout.strip(), "light")
        self.assertEqual(self.sh("sg_tick_class", minute="06").stdout.strip(), "full")

    def test_version_gate(self):
        db = self.root / "dbus.json"
        def ver(v):
            db.write_text(json.dumps({"ss_basic_version_local": v}))
            env = dict(os.environ, SG_POLICY=str(self.policy), SG_PATH=f"{self.root}:{BASE_PATH}",
                       SG_STATE=str(self.root / "state"), MOCK_DB=str(db))
            write_exec(self.root / "dbus", f"""#!{PY}
import json, os, sys
db = json.load(open(os.environ["MOCK_DB"]))
sys.stdout.write(db.get(sys.argv[2], "") if len(sys.argv) > 2 else "")
""")
            return subprocess.run(["/bin/sh", "-c", f'. "{ROOT}/lib.sh"; sg_version_ok'], env=env).returncode
        self.assertEqual(ver("3.6.8"), 0)
        self.assertEqual(ver("3.6.11"), 0)
        self.assertEqual(ver("3.7.0"), 0)
        self.assertEqual(ver("3.6.7"), 1)
        self.assertEqual(ver("3.5.9"), 1)
        self.assertEqual(ver(""), 0)

    def test_sg_log_routes_night_no_healthy_alternate_to_ram_only(self):
        events = self.root / "events.log"
        uptime = self.root / "uptime"
        uptime.write_text("6000.00 1.00\n")
        meminfo = self.root / "meminfo"
        meminfo.write_text("MemAvailable:   81920 kB\n")
        env = dict(
            os.environ,
            SG_STATE=str(self.root / "state"),
            SG_POLICY=str(self.policy),
            SG_PATH=BASE_PATH,
            SG_UPTIME=str(uptime),
            SG_MEMINFO=str(meminfo),
            SG_PERSIST_LOG=str(events),
        )
        messages = [
            "no_healthy_alternate default night_migrate",
            "no_healthy_alternate gcloud_iap failover",
            "no_healthy_alternate default upgrade",
            "no_healthy_alternate default repatriate",
            "failed_admit default 10 rc=3 night_migrate",
            "failed_admit default 10 rc=3 repatriate",
            "failed_admit default 11 rc=1 repatriate",
            "failed_admit default 11 rc=1 night_migrate",
            "failed_admit default 10 rc=3 failover",
            "failed_admit default 10 rc=3 upgrade",
            "committed night_migrate default 11->10",
            "failed_verify unmanaged_rules_changed gcloud_iap:13->10",
            "rolled_back gcloud_iap:13->10",
        ]
        ram_only = {
            "no_healthy_alternate default night_migrate",
            "no_healthy_alternate default repatriate",
            "failed_admit default 10 rc=3 night_migrate",
            "failed_admit default 10 rc=3 repatriate",
        }
        code = "; ".join(f'sg_log "{m}"' for m in messages)
        r = subprocess.run(["/bin/sh", "-c", f'. "{ROOT}/lib.sh"; {code}'],
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        history = (self.root / "state" / "history").read_text()
        events_text = events.read_text()
        for msg in ram_only:
            self.assertIn(msg, history)
            self.assertNotIn(msg, events_text)
        for msg in messages:
            if msg in ram_only:
                continue
            self.assertIn(msg, history)
            self.assertIn(msg, events_text)
        # Persistent events.log remains bounded to 200 lines.
        self.assertLessEqual(len(events_text.splitlines()), 200)
        # RAM history remains bounded to 100 lines even under repeated night/repatriate noise.
        loop = ('i=0; while [ "$i" -lt 120 ]; do '
                'sg_log "no_healthy_alternate default night_migrate"; '
                'sg_log "failed_admit default 10 rc=3 repatriate"; '
                'i=$((i+1)); done')
        r = subprocess.run(["/bin/sh", "-c", f'. "{ROOT}/lib.sh"; {loop}'],
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        history_path = self.root / "state" / "history"
        self.assertEqual(len(history_path.read_text().splitlines()), 100)
        # Repeated night/repatriate noise never reached events.log.
        self.assertEqual(events.read_text(), events_text)




class CommitTests(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_xray()
        self.h.set_db(self.h.base_dbus())
        self.h.env["MOCK_NODES_JSON"] = self.h.write_nodes()
        self.h.env["SG_NOW_MS"] = "1700000000123"
        def all_auto(p):
            for t in p["targets"].values():
                t["mode"] = "auto"
        self.h.write_policy(all_auto)
        (self.h.state / "last_candidate_scan").write_text("6000\n")

    def line(self, action, target, from_id, from_ident, to_id, to_ident,
             priority=1, to_loaded="0", reason="test"):
        return "\t".join([str(priority), action, target, from_id, from_ident, to_id,
                          to_ident, str(to_loaded), "0", "0", reason])

    def execute(self, lines, extra_env=None, write_catalog=True):
        if write_catalog:
            r = self.h.run_script("catalog.sh", self.h.state / "catalog.json")
            self.assertEqual(r.returncode, 0, r.stderr)
        plan = self.h.state / "plan.tsv"
        plan.write_text("\n".join(lines) + ("\n" if lines else ""))
        return self.h.run_script("commit.sh", plan, extra_env=extra_env)

    def rules_now(self):
        return b64_decode(self.h.get_db()["ss_basic_shunt_rules"])

    def apply_calls(self):
        p = self.h.root / "apply.log"
        return p.read_text().splitlines() if p.exists() else []

    def test_rule_and_default_commit_single_apply_and_exact_scoping(self):
        db0 = self.h.get_db()
        old_presets = db0["ss_basic_shunt_custom_presets"]
        old_rules = b64_decode(old_presets and db0["ss_basic_shunt_rules"])
        plan = [
            self.line("failover", "default", "11", "id_11", "10", "id_10", reason="fail_streak=2"),
            self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8", reason="fail_streak=2"),
        ]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])
        db = self.h.get_db()
        self.assertEqual(db["ss_basic_shunt_custom_presets"], old_presets)
        rules = b64_decode(db["ss_basic_shunt_rules"])
        expected = json.loads(json.dumps(old_rules))
        for rule in expected:
            if rule["id"] == "gcloud_iap":
                rule["target_node_id"] = "8"
                rule["target_node_identity"] = "id_8"
        self.assertEqual(rules, expected)
        self.assertEqual(db["ss_basic_shunt_default_node"], "10")
        self.assertEqual(db["ss_basic_shunt_default_node_identity"], "id_10")
        self.assertEqual(db["fss_node_current"], "10")
        self.assertEqual(db["fss_node_current_identity"], "id_10")
        self.assertEqual(db["ssconf_basic_node"], "10")
        self.assertEqual(db["ss_basic_shunt_rule_ts"], "1700000000123")
        xray = json.loads(self.h.xray.read_text())
        tags = {r.get("ruleTag"): r.get("outboundTag") for r in xray["routing"]["rules"]}
        self.assertEqual(tags["fss_gcloud_iap_domain"], "proxy8")
        self.assertEqual(tags["fss_default"], "proxy10")
        self.assertEqual(tags["fss_socks_in"], "proxy10")
        self.assertEqual(tags["fss_internal_proxy_site"], "proxy10")
        self.assertEqual(tags["fss_ai_preserved_domain"], "proxy10")
        self.assertEqual(tags["fss_cm_recording_body_domain"], "direct")
        events = self.h.events.read_text()
        self.assertIn("committed default:11->10,gcloud_iap:19->8", events)
        log = self.h.root.joinpath("probe.log").read_text()
        self.assertIn("8:fast", log)
        self.assertIn("10:fast", log)

    def _combined_plan(self):
        return [
            self.line("failover", "default", "11", "id_11", "10", "id_10"),
            self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8"),
        ]

    def _assert_keys_restored(self, before):
        after = self.h.get_db()
        for key in DEFAULT_KEYS:
            self.assertEqual(after.get(key), before.get(key), key)
        xray = json.loads(self.h.xray.read_text())
        tags = {r.get("ruleTag"): r.get("outboundTag") for r in xray["routing"]["rules"]}
        self.assertEqual(tags["fss_gcloud_iap_domain"], "proxy19")
        self.assertEqual(tags["fss_default"], "proxy11")
        self.assertEqual(tags["fss_socks_in"], "proxy11")

    def test_rc2_hot_reload_deferred_rolls_back_all_eight_keys(self):
        before = self.h.get_db()
        r = self.execute(self._combined_plan(), extra_env={"MOCK_APPLY_FAIL_ONCE": "2"})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self._assert_keys_restored(before)
        self.assertEqual(len(self.apply_calls()), 2)
        events = self.h.events.read_text()
        self.assertIn("hot_reload_deferred_rc2 default:11->10,gcloud_iap:19->8", events)
        self.assertIn("rolled_back default:11->10,gcloud_iap:19->8", events)
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())

    def test_default_only_rc2_rolls_back_five_default_keys(self):
        before = self.h.get_db()
        plan = [self.line("failover", "default", "11", "id_11", "10", "id_10")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_FAIL_ONCE": "2"})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        after = self.h.get_db()
        for key in DEFAULT_KEYS:
            self.assertEqual(after.get(key), before.get(key), key)
        self.assertIn("hot_reload_deferred_rc2 default:11->10", self.h.events.read_text())

    def test_apply_failure_rc75_rolls_back_quarantines_and_returns_1(self):
        before = self.h.get_db()
        r = self.execute(self._combined_plan(), extra_env={"MOCK_APPLY_FAIL_ONCE": "75"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self._assert_keys_restored(before)
        events = self.h.events.read_text()
        self.assertIn("failed_apply rc=75", events)
        self.assertIn("rolled_back", events)
        for ident in ("id_8", "id_10"):
            self.assertEqual((self.h.state / "nodes" / ident / "quarantine_until").read_text().strip(), "7800")
        self.assertIn("failed_candidate_quarantined 8 id_8 until=7800", events)

    def test_post_verify_outbound_failure_rolls_back(self):
        before = self.h.get_db()
        r = self.execute(self._combined_plan(), extra_env={"MOCK_APPLY_SKIP_UPDATE": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self._assert_keys_restored(before)
        events = self.h.events.read_text()
        self.assertIn("failed_verify rule_outbound_gcloud_iap", events)
        self.assertIn("rolled_back", events)
        self.assertEqual((self.h.state / "nodes" / "id_8" / "quarantine_until").read_text().strip(), "7800")
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=rule_outbound_gcloud_iap", diff)
        self.assertIn('["fss_gcloud_iap_domain","proxy19"]', diff)

    def test_xray_pid_change_fails_verification(self):
        before = self.h.get_db()
        r = self.execute(self._combined_plan(), extra_env={"MOCK_APPLY_RESTART_XRAY": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("failed_verify xray_pid_changed", self.h.events.read_text())
        self._assert_keys_restored(before)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=xray_pid_changed", diff)
        self.assertIn('["fss_default","proxy10"]', diff)
        # Local mismatch only rolls back; it does not quarantine candidates.
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        self.assertFalse((self.h.state / "nodes" / "id_10" / "quarantine_until").exists())
        self.assertNotIn("failed_candidate_quarantined", self.h.events.read_text())

    def test_unmanaged_rule_change_fails_verification(self):
        before = self.h.get_db()
        cfg = xray_config()
        cfg["outbounds"][0]["settings"]["password"] = "TOPSECRET-unmanaged-diff"
        self.h.write_xray(cfg)
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_CORRUPT_UNMANAGED": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self._assert_keys_restored(before)
        events = self.h.events.read_text()
        self.assertIn("failed_verify unmanaged_rules_changed", events)
        self.assertIn("rolled_back", events)
        # Local unmanaged-rule drift must not quarantine the healthy candidate.
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        self.assertNotIn("failed_candidate_quarantined", events)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=unmanaged_rules_changed", diff)
        self.assertIn("summary=gcloud_iap:19->8", diff)
        self.assertIn('--- removed_or_changed (before) ---\n["fss_internal_direct_site","direct"]', diff)
        self.assertIn('--- added_or_changed (after) ---\n["fss_internal_direct_site","reject"]', diff)
        self.assertNotIn("TOPSECRET-unmanaged-diff", diff)

    def test_benign_hot_reload_reemit_passes_normalized_unmanaged_check(self):
        cfg = json.loads(self.h.xray.read_text())
        cfg["routing"]["rules"].insert(1, {
            "type": "field", "ruleTag": "fss_internal_direct_ip",
            "ip": ["198.51.100.0/24"], "outboundTag": "direct"})
        self.h.write_xray(cfg)
        before_raw = json.dumps(json.loads(self.h.xray.read_text())["routing"]["rules"], sort_keys=False)
        plan = [self.line("night_migrate", "gcloud_iap", "19", "id_19", "10", "id_10",
                          priority=4, reason="night_rate=1.2->0.3")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_REEMIT_BENIGN": "1"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = json.loads(self.h.xray.read_text())
        after_rules = after["routing"]["rules"]
        # Raw rule JSON really did change (key order and refreshed payload).
        self.assertNotEqual(before_raw, json.dumps(after_rules, sort_keys=False))
        gcloud = [x for x in after_rules if x.get("ruleTag") == "fss_gcloud_iap_domain"][0]
        self.assertEqual(gcloud["outboundTag"], "proxy10")
        self.assertIn("reload-refreshed.test", gcloud["domain"])
        ip_rule = [x for x in after_rules if x.get("ruleTag") == "fss_internal_direct_ip"][0]
        self.assertEqual(ip_rule["outboundTag"], "direct")
        self.assertIn("192.0.2.0/24", ip_rule["ip"])
        # Routing-relevant pairs and order are unchanged apart from the switch.
        self.assertIn("committed gcloud_iap:19->10", self.h.events.read_text())
        self.assertNotIn("failed_verify", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_10" / "quarantine_until").exists())
        self.assertFalse((self.h.state / "last_verify_diff").exists())

    def test_unmanaged_added_rule_fails_verification_without_quarantine(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_UNMANAGED_MUTATION": "add"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify unmanaged_rules_changed", events)
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=unmanaged_rules_changed", diff)
        self.assertIn('["fss_rogue_domain","proxy10"]', diff)

    def test_unmanaged_removed_rule_fails_verification_without_quarantine(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_UNMANAGED_MUTATION": "remove"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("failed_verify unmanaged_rules_changed", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn('--- removed_or_changed (before) ---\n["fss_internal_direct_site","direct"]', diff)

    def test_unmanaged_rule_rename_fails_verification(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_UNMANAGED_MUTATION": "rename"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("failed_verify unmanaged_rules_changed", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn('--- removed_or_changed (before) ---\n["fss_internal_direct_site","direct"]', diff)
        self.assertIn('--- added_or_changed (after) ---\n["fss_internal_direct_site_copy","direct"]', diff)

    def test_dbus_rules_readback_mismatch_does_not_quarantine(self):
        before = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_CORRUPT_DBUS_RULES": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify dbus_rules_readback", events)
        self.assertIn("rolled_back", events)
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        self.assertNotIn("failed_candidate_quarantined", events)
        self._assert_keys_restored(before)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=dbus_rules_readback", diff)
        self.assertIn('["fss_gcloud_iap_domain","proxy8"]', diff)

    def test_unmanaged_rule_reorder_fails_verification(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_UNMANAGED_MUTATION": "reorder"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("failed_verify unmanaged_rules_changed", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("order_changed=1", diff)

    def test_verify_diff_is_bounded_and_secret_free(self):
        cfg = xray_config()
        cfg["outbounds"][0]["settings"]["password"] = "TOPSECRET-bounded-diff"
        self.h.write_xray(cfg)
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_UNMANAGED_MUTATION": "many"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        diff = (self.h.state / "last_verify_diff").read_text()
        lines = diff.splitlines()
        self.assertLessEqual(len(lines), 120)
        self.assertIn("before_count=10", diff)
        self.assertIn("after_count=610", diff)
        self.assertIn('["fss_bulk_0_domain","proxy10"]', diff)
        self.assertNotIn('["fss_bulk_599_domain","proxy10"]', diff)
        self.assertNotIn("TOPSECRET-bounded-diff", diff)

    def test_default_outbound_failure_still_quarantines_candidate(self):
        before = self.h.get_db()
        plan = [self.line("failover", "default", "11", "id_11", "10", "id_10")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_SKIP_SOCKS_IN_UPDATE": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify default_outbound", events)
        self.assertIn("failed_candidate_quarantined 10 id_10 until=7800", events)
        self.assertIn("rolled_back", events)
        self.assertEqual((self.h.state / "nodes" / "id_10" / "quarantine_until").read_text().strip(), "7800")
        self._assert_keys_restored(before)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=default_outbound", diff)
        self.assertIn('["fss_socks_in","proxy11"]', diff)

    def test_default_rule_mismatch_still_quarantines_candidate(self):
        before = self.h.get_db()
        plan = [self.line("failover", "default", "11", "id_11", "10", "id_10")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_SKIP_TAGS_UPDATE": "fss_default"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify default_outbound", events)
        self.assertIn("failed_candidate_quarantined 10 id_10 until=7800", events)
        self.assertEqual((self.h.state / "nodes" / "id_10" / "quarantine_until").read_text().strip(), "7800")
        self._assert_keys_restored(before)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=default_outbound", diff)
        self.assertIn('["fss_default","proxy11"]', diff)

    def test_loopback_biopsy_failure_rolls_back(self):
        before = self.h.get_db()
        self.h.env["MOCK_PROBE_RESULTS"] = json.dumps({"8:fast": [[1, 0]]})
        r = self.execute(self._combined_plan())
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("failed_verify loopback_probe_8_1", self.h.events.read_text())
        self._assert_keys_restored(before)
        log = (self.h.root / "probe.log").read_text()
        self.assertEqual(log.count("8:fast"), 2)  # one settle retry
        self.assertEqual((self.h.state / "nodes" / "id_8" / "quarantine_until").read_text().strip(), "7800")
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=loopback_probe_8_1", diff)

    def test_loopback_probe_resource_skip_is_non_fatal(self):
        self.h.env["MOCK_PROBE_RESULTS"] = json.dumps({"8:fast": [[2, 0]]})
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.h.root / "probe.log").read_text().count("8:fast"), 2)
        self.assertIn("failed_verify_probe_skipped 8 rc=2", self.h.events.read_text())
        self.assertIn("committed gcloud_iap:19->8", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())

    def test_loopback_biopsy_settle_retry_succeeds(self):
        self.h.env["MOCK_PROBE_RESULTS"] = json.dumps({"8:fast": [[1, 0], [0, 1000]]})
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.h.root / "probe.log").read_text().count("8:fast"), 2)
        self.assertIn("committed gcloud_iap:19->8", self.h.events.read_text())
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())

    def test_rollback_check_required_when_restore_apply_also_fails(self):
        before = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_ALWAYS_FAIL": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("rollback_check_required", self.h.events.read_text())
        after = self.h.get_db()
        for key in DEFAULT_KEYS:
            self.assertEqual(after.get(key), before.get(key), key)
        self.assertEqual((self.h.state / "nodes" / "id_8" / "quarantine_until").read_text().strip(), "7800")

    def test_post_verify_live_mismatch_rolls_back(self):
        before = self.h.get_db()
        live_file = self.h.root / "live-rules.json"
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={
            "MOCK_LIVE_RULES_FILE": str(live_file),
            "MOCK_APPLY_DRIFT_LIVE": str(live_file),
        })
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify live_mismatch", events)
        self.assertIn("rollback_check_required", events)
        after = self.h.get_db()
        for key in DEFAULT_KEYS:
            self.assertEqual(after.get(key), before.get(key), key)
        # Local live drift is not a candidate-specific failure.
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        self.assertNotIn("failed_candidate_quarantined", events)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=live_mismatch", diff)

    def test_malformed_post_apply_xray_still_saves_diff_and_rolls_back(self):
        before = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_APPLY_CORRUPT_XRAY_JSON": "1"})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        events = self.h.events.read_text()
        self.assertIn("failed_verify live_mismatch", events)
        self.assertFalse((self.h.state / "nodes" / "id_8" / "quarantine_until").exists())
        self.assertNotIn("failed_candidate_quarantined", events)
        after = self.h.get_db()
        for key in DEFAULT_KEYS:
            self.assertEqual(after.get(key), before.get(key), key)
        diff = (self.h.state / "last_verify_diff").read_text()
        self.assertIn("reason=live_mismatch", diff)
        self.assertIn("after_hash=unavailable", diff)

    def test_toctou_stamp_mismatch_skips_without_writes(self):
        before = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"MOCK_FLOCK_MUTATE": "ss_basic_shunt_default_node"})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        after = self.h.get_db()
        self.assertEqual(after["ss_basic_shunt_rules"], before["ss_basic_shunt_rules"])
        self.assertEqual(after["ss_basic_shunt_rule_ts"], before["ss_basic_shunt_rule_ts"])
        self.assertIn("commit_skip_precondition_changed", self.h.events.read_text())

    def test_invalid_or_observe_plan_lines_dropped_without_writes(self):
        db = self.h.get_db()
        def observe(p):
            for t in p["targets"].values():
                t["mode"] = "auto"
            p["targets"]["gcloud_iap"]["mode"] = "observe"
            p["targets"]["google_ai"]["mode"] = "observe"
        self.h.write_policy(observe)
        plan = [
            self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8"),
            self.line("failover", "google_ai", "13", "id_13", "14", "id_14"),
            self.line("failover", "unknown_target", "1", "id_1", "2", "id_2"),
            self.line("failover", "docker_hub_pull", "9", "id_9", "20", "id_20"),  # VLESS not probeable
            self.line("failover", "docker_hub_pull", "9", "id_9", "8", "wrong_ident"),
        ]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertEqual(self.h.get_db(), db)
        events = self.h.events.read_text()
        self.assertIn("commit_skip_mode gcloud_iap", events)
        self.assertIn("commit_skip_unknown_target unknown_target", events)
        self.assertIn("commit_skip_candidate docker_hub_pull 20", events)
        self.assertIn("commit_skip_candidate docker_hub_pull 8", events)

    def test_node_not_in_fss_node_order_is_dropped(self):
        db = self.h.get_db()
        db["fss_node_order"] = ",".join(n["id"] for n in NODES if n["id"] != "8")
        self.h.set_db(db)
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertIn("commit_skip_not_in_order gcloud_iap 8", self.h.events.read_text())

    def test_reconcile_with_empty_from_id_is_accepted(self):
        db = self.h.get_db()
        rules = b64_decode(db["ss_basic_shunt_rules"])
        for r in rules:
            if r["id"] == "ai_preserved":
                r["target_node_id"] = ""
                r["target_node_identity"] = "id_10"
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)
        plan = [self.line("reconcile", "ai_preserved", "-", "id_10", "10", "id_10", priority=0)]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ai = [x for x in self.rules_now() if x["id"] == "ai_preserved"][0]
        self.assertEqual((ai["target_node_id"], ai["target_node_identity"]), ("10", "id_10"))
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])
        self.assertIn("10:fast", (self.h.root / "probe.log").read_text())

    def test_reconcile_only_updates_identity_and_skips_biopsy(self):
        rules = b64_decode(self.h.get_db()["ss_basic_shunt_rules"])
        for r in rules:
            if r["id"] == "google_ai":
                r.pop("target_node_identity", None)
        db = self.h.get_db()
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)
        plan = [self.line("reconcile", "google_ai", "13", "id_13", "13", "id_13", priority=0)]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rules_after = self.rules_now()
        ga = [x for x in rules_after if x["id"] == "google_ai"][0]
        self.assertEqual(ga["target_node_identity"], "id_13")
        self.assertEqual(ga["target_node_id"], "13")
        self.assertNotIn("13:fast", (self.h.root / "probe.log").read_text() if (self.h.root / "probe.log").exists() else "")

    def test_default_only_commit_keeps_rules_b64_and_updates_socks(self):
        before = self.h.get_db()
        plan = [self.line("failover", "default", "11", "id_11", "10", "id_10")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        db = self.h.get_db()
        self.assertEqual(db["ss_basic_shunt_rules"], before["ss_basic_shunt_rules"])
        self.assertEqual(db["fss_node_current"], "10")
        self.assertEqual(db["ss_basic_shunt_default_node"], "10")
        self.assertEqual(db["ss_basic_shunt_rule_ts"], "1700000000123")
        xray = json.loads(self.h.xray.read_text())
        tags = {r.get("ruleTag"): r.get("outboundTag") for r in xray["routing"]["rules"]}
        for tag in ("fss_default", "fss_socks_in", "fss_internal_proxy_site", "fss_status_probe",
                    "fss_dns_udp_relay", "fss_internal_proxy_cidr"):
            if tag in tags:
                self.assertEqual(tags[tag], "proxy10", tag)
        self.assertEqual(tags["fss_cm_recording_body_domain"], "direct")

    def test_default_target_changed_after_plan_is_rejected(self):
        plan = [self.line("failover", "default", "11", "id_11", "10", "id_10")]
        db = self.h.get_db()
        db["ss_basic_shunt_default_node"] = "8"
        db["ss_basic_shunt_default_node_identity"] = "id_8"
        self.h.set_db(db)
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertIn("commit_skip_precondition_default_changed", self.h.events.read_text())

    def test_missing_hot_state_applied_blocks_commit(self):
        (self.h.hot_state / "applied").unlink()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertIn("commit_skip_precondition_pending", self.h.events.read_text())

    def test_disabled_false_rule_cannot_be_committed(self):
        db = self.h.get_db()
        rules = b64_decode(db["ss_basic_shunt_rules"])
        for r in rules:
            if r["id"] == "gcloud_iap":
                r["enabled"] = False
        db["ss_basic_shunt_rules"] = b64_json(rules)
        self.h.set_db(db)
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertIn("commit_skip_precondition_rule_changed", self.h.events.read_text())

    def test_unwritable_lock_directory_skips_without_writes(self):
        before = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        r = self.execute(plan, extra_env={"SG_LOCK": str(self.h.root / "missing-dir" / "fancyss.lock")})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertEqual(self.h.get_db(), before)
        self.assertIn("commit_skip_lock_unavailable", self.h.events.read_text())

    def test_empty_plan_is_a_noop(self):
        r = self.execute([])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.apply_calls(), [])

    def test_precondition_gates_block_without_writes(self):
        base_db = self.h.get_db()
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        pending = self.h.hot_state / "pending"

        def reset_db(**changes):
            db = json.loads(json.dumps(base_db))
            db.update({k: str(v) for k, v in changes.items()})
            self.h.set_db(db)

        cases = [
            ("pending_file", lambda: pending.touch(), {}, "commit_skip_precondition_pending"),
            ("disabled", lambda: reset_db(ss_basic_enable="0"), {}, "commit_skip_precondition_disabled"),
            ("postsave", lambda: reset_db(fss_node_postsave_ids="8,9"), {}, "commit_skip_precondition_postsave"),
            ("mode", lambda: reset_db(ss_basic_mode="3"), {}, "commit_skip_precondition_mode"),
            ("hot_off", lambda: reset_db(ss_basic_shunt_hot_reload="0"), {}, "commit_skip_precondition_hot_reload"),
            ("version", lambda: reset_db(ss_basic_version_local="3.6.7"), {}, "commit_skip_precondition_version"),
            ("native_failover", lambda: reset_db(ss_failover_enable="1"), {}, "native_failover_conflict"),
            ("webtest", lambda: (self.h.root / "webtest.lock").touch(), {}, "commit_skip_precondition_webtest"),
            ("busy", lambda: reset_db(), {"MOCK_FLOCK_BUSY": "1"}, "commit_skip_busy"),
            ("memory", lambda: reset_db(), {"SG_MEMINFO": str(self.h.root / "meminfo")}, "commit_skip_precondition_memory"),
            ("live_drift", lambda: reset_db(), {"MOCK_LIVE_RULES_JSON": '{"rules":[]}'}, "commit_skip_precondition_live_drift"),
            ("rule_changed", lambda: reset_db(ss_basic_shunt_rules=b64_json([
                dict(r, target_node_id="10") if r["id"] == "gcloud_iap" else r
                for r in b64_decode(base_db["ss_basic_shunt_rules"])])), {}, "commit_skip_precondition_rule_changed"),
            ("invariant_direct", lambda: reset_db(ss_basic_shunt_rules=b64_json([
                dict(r, target_node_id="11") if r["id"] == "cm_recording_body" else r
                for r in b64_decode(base_db["ss_basic_shunt_rules"])])), {}, "commit_skip_precondition_invariant"),
        ]
        self.assertEqual(self.h.run_script("catalog.sh", self.h.state / "catalog.json").returncode, 0)
        for name, setup, env, expected in cases:
            with self.subTest(case=name):
                reset_db()
                pending.unlink(missing_ok=True)
                (self.h.root / "webtest.lock").unlink(missing_ok=True)
                (self.h.root / "apply.log").unlink(missing_ok=True)
                if name == "memory":
                    self.h.meminfo.write_text("MemAvailable:   20000 kB\n")
                else:
                    self.h.meminfo.write_text("MemAvailable:   81920 kB\n")
                setup()
                if name == "busy":
                    (self.h.root / "apply.log").unlink(missing_ok=True)
                r = self.execute(plan, extra_env=env, write_catalog=False)
                self.assertEqual(r.returncode, 2, f"{name}: {r.stdout} {r.stderr}")
                self.assertIn(expected, self.h.events.read_text(), name)
                self.assertFalse((self.h.root / "apply.log").exists(), name)
                if name not in ("rule_changed", "invariant_direct", "busy", "live_drift"):
                    self.assertEqual(self.h.get_db()["ss_basic_shunt_rules"], base_db["ss_basic_shunt_rules"], name)
                    self.assertEqual(self.h.get_db()["ss_basic_shunt_rule_ts"], base_db["ss_basic_shunt_rule_ts"], name)
        # order-invariant violation: cm rule after internal proxy site
        reset_db()
        pending.unlink(missing_ok=True)
        x = xray_config()
        rules = x["routing"]["rules"]
        cm = [r for r in rules if r["ruleTag"] == "fss_cm_recording_body_domain"][0]
        rules.remove(cm)
        rules.append(cm)
        self.h.write_xray(x)
        self.h.env["APPLY"] = ""
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2)
        self.assertIn("commit_skip_precondition_invariant", self.h.events.read_text())

    def test_rule_commit_still_works_when_default_is_direct(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8")]
        db = self.h.get_db()
        db["ss_basic_shunt_default_node"] = "DIRECT"
        db["ss_basic_shunt_default_node_identity"] = ""
        self.h.set_db(db)
        # unrelated plan line still works even when default is DIRECT
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])

    def test_loaded_destination_uses_24m_threshold(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "13", "id_13", to_loaded="1")]
        self.h.meminfo.write_text("MemAvailable:   30000 kB\n")
        r = self.execute(plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])

    def test_unloaded_destination_requires_64m(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "8", "id_8", to_loaded="0")]
        self.h.meminfo.write_text("MemAvailable:   56000 kB\n")
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("commit_skip_precondition_memory", self.h.events.read_text())
        self.h.meminfo.write_text("MemAvailable:   70000 kB\n")
        r2 = self.execute(plan)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])

    def test_commit_respects_primary_and_legacy_hold_under_lock(self):
        plan = [self.line("failover", "gcloud_iap", "19", "id_19", "13", "id_13", to_loaded="1")]
        (self.h.state / "hold").touch()
        r = self.execute(plan)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("commit_skip_precondition_hold", self.h.events.read_text())
        self.assertEqual(self.apply_calls(), [])
        (self.h.state / "hold").unlink()
        legacy = self.h.root / "legacy-commit-hold"
        legacy.mkdir()
        (legacy / "hold").touch()
        r2 = self.execute(plan, extra_env={"SG_LEGACY_STATE": str(legacy)})
        self.assertEqual(r2.returncode, 2, r2.stdout + r2.stderr)
        self.assertEqual(self.apply_calls(), [])



class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.h = BaseHarness(self)
        self.h.write_xray()
        self.h.set_db(self.h.base_dbus())
        self.h.env["MOCK_NODES_JSON"] = self.h.write_nodes()
        self.h.env["SG_HOUR"] = "12"
        self.h.env["SG_MINUTE"] = "01"
        def policy(p):
            for name, cfg in p["targets"].items():
                cfg["mode"] = "auto" if name == "default" else "off"
            p["global"]["candidate_scan_interval_sec"] = 1000000
        self.h.write_policy(policy)
        (self.h.state / "last_candidate_scan").write_text("6000\n")
        self.h.env["MOCK_PROBE_RESULTS"] = json.dumps({"11:default_full": [[1, 0], [1, 0], [1, 0]]})

    def monitor(self, action="auto", extra=None):
        env = {"SG_TICK": "full"}
        if extra:
            env.update(extra)
        return self.h.run_script("monitor.sh", action, extra_env=env)

    def apply_calls(self):
        p = self.h.root / "apply.log"
        return p.read_text().splitlines() if p.exists() else []

    def test_end_to_end_failover_tick_commit_and_finalize(self):
        r = self.monitor()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.h.get_db()["ss_basic_shunt_default_node"], "11")
        self.assertEqual(self.apply_calls(), [])
        self.assertEqual((self.h.state / "targets" / "default" / "fail_streak").read_text().strip(), "1")

        r = self.monitor()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        db = self.h.get_db()
        self.assertEqual(db["ss_basic_shunt_default_node"], "10")
        self.assertEqual(db["ss_basic_shunt_default_node_identity"], "id_10")
        self.assertEqual(db["fss_node_current"], "10")
        self.assertEqual(db["ssconf_basic_node"], "10")
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])
        self.assertIn("committed default:11->10", self.h.events.read_text())

        self.h.uptime.write_text("6400.00 1.00\n")
        r = self.monitor()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), ["start_shunt_hot"])
        self.assertIn("committed failover default 11->10", self.h.history())
        self.assertEqual((self.h.state / "targets" / "default" / "active_id").read_text().strip(), "10")

    def test_observe_action_never_commits(self):
        self.monitor("observe")
        r = self.monitor("observe")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.apply_calls(), [])
        self.assertEqual(self.h.get_db()["ss_basic_shunt_default_node"], "11")
        self.assertIn("recommend default failover 11->10", self.h.history())
        self.assertFalse((self.h.state / "plan.tsv").read_text().strip())

    def test_hold_uses_lightweight_held_probe_only(self):
        (self.h.state / "hold").touch()
        curl_log = self.h.root / "curl.log"
        write_exec(self.h.bin / "curl-fancyss", f"""#!/bin/sh
echo "$*" >> "{curl_log}"
echo "404 0.30"
""")
        r = self.monitor()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("held default 11", self.h.history())
        self.assertIn("-sI", curl_log.read_text())
        self.assertEqual(self.apply_calls(), [])
        self.assertFalse((self.h.state / "targets" / "default" / "fail_streak").exists())
        self.assertNotIn("11:fast", (self.h.root / "probe.log").read_text() if (self.h.root / "probe.log").exists() else "")

    def test_gates_disabled_mode_and_native_failover(self):
        disabled = self.h.root / "disabled"
        disabled.touch()
        r = self.monitor(extra={"SG_DISABLED": str(disabled)})
        self.assertEqual(r.returncode, 0)
        self.assertFalse((self.h.state / "catalog.json").exists())
        disabled.unlink()
        self.h.update_db(ss_basic_enable="0")
        r = self.monitor()
        self.assertIn("unavailable disabled", self.h.history())
        self.h.update_db(ss_basic_enable="1", ss_basic_mode="3")
        r = self.monitor()
        self.assertIn("unavailable not_mode7", self.h.history())
        self.h.update_db(ss_basic_mode="7", ss_failover_enable="1")
        r = self.monitor()
        self.assertIn("native_failover_conflict", self.h.history())
        self.assertFalse((self.h.state / "plan.tsv").exists())
        self.assertEqual(self.apply_calls(), [])

    def test_status_is_read_only(self):
        self.monitor("observe")
        before = {str(p.relative_to(self.h.root)): p.read_bytes()
                  for p in list(self.h.state.rglob("*")) + [self.h.db_path, self.h.xray]
                  if p.is_file()}
        r = self.monitor("status")
        self.assertEqual(r.returncode, 0, r.stderr)
        after = {str(p.relative_to(self.h.root)): p.read_bytes()
                 for p in list(self.h.state.rglob("*")) + [self.h.db_path, self.h.xray]
                 if p.is_file()}
        self.assertEqual(before, after)
        out = r.stdout
        self.assertIn("schedule_minutes=1,6,11,16", out)
        self.assertIn("night_window=02:00-05:00 enabled=1", out)
        self.assertIn("target=default mode=auto", out)
        self.assertIn("node=11 ", out)
        self.assertIn("node=20 ", out)

    def test_legacy_gcloud_cron_blocks_auto_until_disabled(self):
        write_exec(self.h.bin / "cru", "#!/bin/sh\n"
                   "if [ \"$1\" = l ]; then echo '1,11,21,31,41,51 * * * * /bin/sh /jffs/scripts/gcloud-shunt/monitor.sh auto >/dev/null 2>&1 #fss_gcloud_quality#'; fi\n")
        r = self.monitor("auto")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("legacy_gcloud_conflict", self.h.history())
        self.assertEqual(self.apply_calls(), [])
        self.assertFalse((self.h.state / "plan.tsv").exists())
        # observe mode is allowed alongside legacy cron
        r = self.monitor("observe")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.h.state / "plan.tsv").exists())

    def test_plan_action_is_dry_run_without_pending_or_commit(self):
        self.assertEqual(self.monitor("plan").returncode, 0)
        r = self.monitor("plan")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = (self.h.state / "plan.tsv").read_text()
        self.assertIn("failover\tdefault\t11\tid_11\t10\tid_10", plan)
        self.assertEqual(self.apply_calls(), [])
        self.assertEqual(self.h.get_db()["ss_basic_shunt_default_node"], "11")
        self.assertEqual(list(self.h.state.glob("targets/*/pending")), [])

    def test_legacy_gcloud_hold_file_is_respected(self):
        legacy = self.h.root / "legacy-state"
        legacy.mkdir()
        (legacy / "hold").touch()
        curl_log = self.h.root / "curl.log"
        write_exec(self.h.bin / "curl-fancyss", f"""#!/bin/sh
echo "$*" >> "{curl_log}"
echo "404 0.30"
""")
        r = self.monitor("auto", extra={"SG_LEGACY_STATE": str(legacy)})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("held default 11", self.h.history())
        self.assertIn("-sI", curl_log.read_text())
        self.assertFalse((self.h.root / "probe.log").exists())
        self.assertEqual(self.apply_calls(), [])

    def test_hold_with_unloaded_active_node_logs_not_loaded(self):
        self.h.update_db(ss_basic_shunt_default_node="8",
                         ss_basic_shunt_default_node_identity="id_8",
                         fss_node_current="8", fss_node_current_identity="id_8", ssconf_basic_node="8")
        (self.h.state / "hold").touch()
        r = self.monitor("auto")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("held default 8 not_loaded", self.h.history())
        self.assertEqual(self.apply_calls(), [])


class AnyTlsGuardTests(unittest.TestCase):
    SCRIPT = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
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
        self.db = self.root / "dbus.json"
        self.db.write_text(json.dumps({"ss_basic_enable": "1", "ss_basic_mode": "7"}))
        text = (ROOT / "anytls_guard.sh").read_text().replace("kill -", f"{self.bin}/kill -")
        self.guard = self.root / "anytls_guard.sh"
        self.guard.write_text(text)
        self.guard.chmod(0o700)
        (self.proc / "uptime").write_text("5000.00 100.00\n")
        (self.proc / "meminfo").write_text("MemAvailable:   102400 kB\n")
        for name, body in {
            "dbus": f"""#!{PY}
import json, os, sys
db = json.load(open(os.environ["MOCK_DB"]))
sys.stdout.write(db.get(sys.argv[2], "") if len(sys.argv) > 2 else "")
""",
            "flock": "exit 0",
            "logger": "exit 0",
            "netstat": 'printf "tcp 0 0 127.0.0.1:19243 0.0.0.0:* LISTEN 99/anytls-zig\\n"',
            "pidof": f"""#!{PY}
import os, sys
if sys.argv[1] == "xray":
    print("1234")
else:
    try:
        print(open(os.environ["SG_PIDS_FILE"]).read().strip())
    except Exception:
        pass
""",
            "date": 'if [ "$1" = "+%H" ]; then echo "${FAKE_HOUR:-12}"; else /bin/date "$@"; fi',
            "kill": f"""#!/bin/sh
if [ "$1" = "-0" ]; then
    test -e "{self.root}/alive"
else
    echo "$*" >> "{self.root}/kills"
    rm -f "{self.root}/alive"
fi
""",
            "usleep": "exit 0",
        }.items():
            write_exec(self.bin / name, body + "\n")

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
            f'echo started >> "{self.root}/starts"; '
            f'mkdir -p "{self.proc}/200"; '
            f'printf "/koolshare/bin/anytls-zig\\0-c\\0{self.conf}\\0" > "{self.proc}/200/cmdline"; '
            f'printf "VmRSS:\\t4096 kB\\nThreads:\\t2\\n" > "{self.proc}/200/status"; '
            f'echo 200 > "{self.pid_file}"; echo 200 > "{self.root}/pids"; touch "{self.root}/alive"'
        )
        env = dict(
            os.environ,
            SG_PATH=f"{self.bin}:{BASE_PATH}",
            SG_STATE=str(self.state),
            SG_PERSIST_LOG=str(self.root / "events.log"),
            SG_LOCK=str(self.root / "fancyss.lock"),
            SG_ANYTLS_CONF=str(self.conf),
            SG_ANYTLS_PID=str(self.pid_file),
            SG_ANYTLS_MD5=str(self.md5_file),
            SG_PENDING_FILE=str(self.root / "pending"),
            SG_WEBTEST_LOCK=str(self.root / "webtest.lock"),
            SG_PROC_ROOT=str(self.proc),
            SG_SIDECAR_CMD=sidecar_cmd,
            SG_PIDS_FILE=str(self.root / "pids"),
            MOCK_DB=str(self.db),
        )
        if extra_env:
            env.update(extra_env)
        return subprocess.run(["/bin/sh", str(self.guard), action], env=env, capture_output=True, text=True)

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

    def test_hard_rss_and_hard_mem_tightened_thresholds(self):
        self._set_proc(100, 74000)  # >= 72 MiB (73728 kB)
        r = self._run_guard(extra_env={"FAKE_HOUR": "14"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("anytls_recycled reason=hard_rss old_rss=74000kB new_rss=4096kB",
                      (self.state / "history").read_text())
        self._set_proc(200, 74000)
        r2 = self._run_guard(extra_env={"FAKE_HOUR": "14"})
        self.assertEqual(r2.returncode, 0)
        self.assertEqual((self.root / "starts").read_text().split(), ["started"])

        # hard_mem < 44 MiB (45056 kB) with RSS >= 40 MiB (40960 kB)
        (self.state / "anytls_recycled").unlink(missing_ok=True)
        (self.root / "starts").unlink(missing_ok=True)
        (self.proc / "meminfo").write_text("MemAvailable:   44000 kB\n")
        self._set_proc(100, 42000)
        r3 = self._run_guard(extra_env={"FAKE_HOUR": "14"})
        self.assertEqual(r3.returncode, 0, r3.stderr)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("reason=hard_mem", (self.state / "history").read_text())

    def test_quiet_hour_soft_rss_only_in_03_04_window(self):
        self._set_proc(100, 42000)  # >= 40 MiB (40960 kB)
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "15"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "03"}).returncode, 0)
        self.assertTrue((self.root / "starts").exists())
        self.assertIn("reason=quiet_rss", (self.state / "history").read_text())
        (self.state / "anytls_recycled").unlink(missing_ok=True)
        (self.root / "starts").unlink(missing_ok=True)
        self._set_proc(100, 42000)
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "04"}).returncode, 0)
        self.assertTrue((self.root / "starts").exists())

    def test_stale_webtest_pid_allows_recycle_live_blocks(self):
        wpf = self.root / "webtest.pid"
        (self.root / "webtest.lock").touch()
        write_exec(self.bin / "kill", f"""#!/bin/sh
if [ "$1" = "-0" ]; then
    if [ "$2" = "99999" ]; then exit 1; fi
    if [ "$2" = "88888" ]; then exit 0; fi
    test -e "{self.root}/alive"
else
    echo "$*" >> "{self.root}/kills"
    rm -f "{self.root}/alive"
fi
""")
        self._set_proc(100, 80000)
        wpf.write_text("88888\n")
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14", "SG_WEBTEST_PID": str(wpf)}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        wpf.write_text("99999\n")
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14", "SG_WEBTEST_PID": str(wpf)}).returncode, 0)
        self.assertTrue((self.root / "starts").exists())

    def test_pending_webtest_disabled_and_mode_gates(self):
        # pending hot-reload transaction blocks respawn
        (self.root / "pending").write_text("1\n")
        self.assertEqual(self._run_guard().returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        # live high-RSS sidecar is not recycled during pending or webtest
        self._set_proc(100, 100000)
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        (self.root / "pending").unlink()
        (self.root / "webtest.lock").touch()
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        (self.root / "webtest.lock").unlink()
        # disabled marker
        (self.root / "disabled").touch()
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        (self.root / "disabled").unlink()
        # enable/mode interlocks
        self.db.write_text(json.dumps({"ss_basic_enable": "0", "ss_basic_mode": "7"}))
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        self.db.write_text(json.dumps({"ss_basic_enable": "1", "ss_basic_mode": "3"}))
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertFalse((self.root / "starts").exists())

    def test_legacy_gcloud_hold_suppresses_recycle_but_not_respawn(self):
        legacy = self.root / "legacy-state"
        legacy.mkdir()
        (legacy / "hold").touch()
        self._set_proc(100, 120000)
        r = self._run_guard(extra_env={"SG_LEGACY_STATE": str(legacy), "FAKE_HOUR": "14"})
        self.assertEqual(r.returncode, 0)
        self.assertFalse((self.root / "starts").exists())
        (self.root / "pids").write_text("")
        self.pid_file.write_text("")
        r = self._run_guard(extra_env={"SG_LEGACY_STATE": str(legacy), "FAKE_HOUR": "14"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "starts").exists())

    def test_recycle_cooldown_expires(self):
        self._set_proc(100, 100000)
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertEqual((self.root / "starts").read_text().split(), ["started"])
        self._set_proc(200, 100000)
        (self.proc / "uptime").write_text("7000.00 1.00\n")  # 2000s > 1800s cooldown
        self.assertEqual(self._run_guard(extra_env={"FAKE_HOUR": "14"}).returncode, 0)
        self.assertEqual((self.root / "starts").read_text().split(), ["started", "started"])

    def test_status_reports_alive_and_dead(self):
        r = self._run_guard("status")
        self.assertIn("state=dead", r.stdout)
        self._set_proc(100, 8192)
        r = self._run_guard("status")
        self.assertIn("state=alive pid=100 rss_kb=8192", r.stdout)

    def test_log_event_retains_200_lines_in_events_log(self):
        events = self.root / "events.log"
        events.write_text("".join(f"line-{i:03d}\n" for i in range(1, 181)))
        r = self._run_guard()
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = events.read_text().splitlines()
        self.assertEqual(len(lines), 181)
        self.assertEqual(lines[0], "line-001")
        self.assertIn("anytls_respawned", lines[-1])
        self.assertEqual(list(self.root.glob("events.log.new.*")), [])

        events.write_text("".join(f"line-{i:03d}\n" for i in range(1, 211)))
        (self.root / "pids").write_text("")
        self.pid_file.write_text("")
        r2 = self._run_guard()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        lines2 = events.read_text().splitlines()
        self.assertEqual(len(lines2), 200)
        self.assertEqual(lines2[0], "line-012")
        self.assertNotIn("line-011", lines2)
        self.assertIn("anytls_respawned", lines2[-1])
        self.assertEqual(list(self.root.glob("events.log.new.*")), [])


class BootScheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "shunt-guard"
        self.home.mkdir()
        shutil.copy(ROOT / "boot.sh", self.home / "boot.sh")
        shutil.copy(ROOT / "policy.json", self.home / "policy.json")
        (self.home / "monitor.sh").touch()
        self.state = self.root / "state"
        (self.root / "crontabs").mkdir()
        self.cron = self.root / "jobs"
        self.other = "0 6 * * * unrelated #other#\n"
        self.cron.write_text(self.other)
        self.job = (
            f"1,6,11,16,21,26,31,36,41,46,51,56 * * * * /bin/sh {self.home}/monitor.sh auto "
            ">/dev/null 2>&1 #fss_shunt_guard#\n"
        )
        for name, body in {
            "pidof": "test -f ready",
            "flock": "test ! -e locked",
            "logger": "exit 0",
            "cru": f"""#!/bin/sh
case "$1" in
    l) cat "{self.cron}";;
    a) echo add >> "{self.root}/edits"
       [ ! -e "{self.root}/drop" ] || exit 0
       echo "$3 #$2#" >> "{self.cron}";;
    d) echo delete >> "{self.root}/edits"
       grep -vF "#$2#" "{self.cron}" > "{self.root}/new" && mv "{self.root}/new" "{self.cron}";;
    *) exit 2;;
esac
""",
            "sleep": f"""#!/bin/sh
echo "$1" >> "{self.root}/delays"
case $(wc -l < "{self.root}/delays" | tr -d ' ') in
    1) touch "{self.root}/ready" "{self.root}/drop";;
    2) mv "{self.root}/drop" "{self.root}/dropped";;
    3) grep -v '#fss_shunt_guard#' "{self.cron}" > "{self.root}/new" && mv "{self.root}/new" "{self.cron}";;
    4) mv "{self.home}/monitor.sh" "{self.root}/stopped";;
    *) exit 1;;
esac
""",
        }.items():
            write_exec(self.root / name, body + "\n")

    def boot_run(self, mode="ensure"):
        env = dict(os.environ, SG_HOME=str(self.home), SG_STATE=str(self.state),
                   SG_CRONTAB_DIR=str(self.root / "crontabs"),
                   SG_PATH=f"{self.root}:{BASE_PATH}")
        return subprocess.run(["/bin/sh", str(self.home / "boot.sh"), mode],
                              env=env, cwd=self.root, timeout=10).returncode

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
        (self.home / "disabled").touch()
        self.assertEqual(self.boot_run(), 0)
        self.assertEqual(self.cron.read_text(), self.other)
        self.assertFalse((self.root / "edits").exists())

    def test_cron_minutes_override_from_policy(self):
        import re
        p = json.loads((self.home / "policy.json").read_text())
        p["schedule"]["cron_minutes"] = "3,8,13,18,23,28,33,38,43,48,53,58"
        (self.home / "policy.json").write_text(json.dumps(p))
        (self.root / "ready").touch()
        self.assertEqual(self.boot_run(), 0)
        self.assertIn("3,8,13,18,23,28,33,38,43,48,53,58 * * * * /bin/sh", self.cron.read_text())
        self.assertTrue(self.cron.read_text().endswith("#fss_shunt_guard#\n"))


class InstallRollbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.dest = self.root / "dest"
        self.hook = self.root / "services-start"
        self.hook.write_text("#!/bin/sh\necho original\n")
        self.hook.chmod(0o755)
        self.state = self.root / "state"
        (self.root / "crontabs").mkdir()
        self.cron = self.root / "jobs"
        self.cron.write_text("0 6 * * * other #other#\n")
        (self.root / "no-legacy").mkdir()
        (self.root / "no-legacy" / "keep.txt").write_text("legacy\n")
        write_exec(self.root / "no-legacy" / "boot.sh",
                   f"#!/bin/sh\necho \"$1\" >> \"{self.root}/legacy.log\"\n")
        self.db = self.root / "dbus.json"
        self.db.write_text(json.dumps({
            "ss_basic_shunt_rules": "old-rules",
            "ss_basic_shunt_custom_presets": "old-presets",
            "ss_basic_shunt_default_node": "11",
            "ss_basic_shunt_default_node_identity": "id_11",
            "fss_node_current": "11",
            "fss_node_current_identity": "id_11",
            "ssconf_basic_node": "11",
            "ss_basic_shunt_rule_ts": "111",
        }))
        for name, body in {
            "dbus": f"""#!{PY}
import json, os, sys
p = os.environ["MOCK_DB"]
db = json.load(open(p))
args = sys.argv[1:]
if args and args[0] == "get":
    sys.stdout.write(str(db.get(args[1], "")))
elif args and args[0] == "set":
    k, _, v = (args[1] if len(args) > 1 else "").partition("=")
    db[k] = v
    json.dump(db, open(p, "w"))
elif args and args[0] == "remove":
    db.pop(args[1], None)
    json.dump(db, open(p, "w"))
""",
            "cru": f"""#!/bin/sh
case "$1" in
    l) cat "{self.cron}";;
    a) [ "$MOCK_CRU_FAIL" != 1 ] || exit 1
       echo "$3 #$2#" >> "{self.cron}";;
    d) grep -vF "#$2#" "{self.cron}" > "{self.root}/new" && mv "{self.root}/new" "{self.cron}";;
    *) exit 2;;
esac
""",
            "pidof": 'echo 777\n',
            "flock": "exit 0\n",
            "logger": "exit 0\n",
            "nohup": f'echo start >> "{self.root}/nohup.log"\n',
        }.items():
            write_exec(self.bin / name, body + "\n")

    def env(self, extra=None):
        e = dict(os.environ,
                 SG_PATH=f"{self.bin}:{BASE_PATH}",
                 MOCK_DB=str(self.db),
                 SG_SRC=str(ROOT),
                 SG_DEST=str(self.dest),
                 SG_HOOK=str(self.hook),
                 SG_STATE=str(self.state),
                 SG_LEGACY_DEST=str(self.root / "no-legacy"),
                 SG_CRONTAB_DIR=str(self.root / "crontabs"),
                 SG_BACKUP_TS="20261228-000000",
                 SG_CRON_MINUTES="3,8,13,18,23,28,33,38,43,48,53,58")
        if extra:
            e.update(extra)
        return e

    def test_install_then_rollback_restores_hook_cron_and_optional_dbus(self):
        r = subprocess.run(["/bin/sh", str(ROOT / "install.sh")], env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("installed backup=", r.stdout)
        self.assertIn("scheduled", r.stdout)
        # hook appended once, original preserved
        hook = self.hook.read_text()
        self.assertTrue(hook.startswith("#!/bin/sh\necho original\n"))
        self.assertIn(f"/bin/sh {self.dest}/boot.sh", hook)
        # scripts and policy copied, schedule override applied
        for f in ("monitor.sh", "commit.sh", "policy_eval.sh", "lib.sh", "anytls_guard.sh", "boot.sh"):
            self.assertTrue((self.dest / f).exists(), f)
        pol = json.loads((self.dest / "policy.json").read_text())
        self.assertEqual(pol["schedule"]["cron_minutes"], "3,8,13,18,23,28,33,38,43,48,53,58")
        self.assertTrue(all(v["mode"] == "observe" for v in pol["targets"].values()))
        # backup has services-start + 8 dbus snapshots
        backup = self.dest / "backup-20261228-000000"
        self.assertTrue((backup / "services-start.before").exists())
        for key in DEFAULT_KEYS:
            self.assertTrue((backup / "dbus" / key).exists(), key)
        self.assertEqual((backup / "dbus" / "ss_basic_shunt_rules").read_text(), "old-rules")
        # cron job registered with override and unique tag
        self.assertIn("3,8,13,18,23,28,33,38,43,48,53,58 * * * * /bin/sh", self.cron.read_text())
        self.assertEqual(self.cron.read_text().count("#fss_shunt_guard#"), 1)
        self.assertIn("start", (self.root / "nohup.log").read_text())
        # legacy gcloud-shunt tree is only fingerprinted, never modified
        manifest = backup / "gcloud-shunt.manifest"
        self.assertTrue(manifest.exists())
        self.assertIn("keep.txt", manifest.read_text())
        self.assertEqual((self.root / "no-legacy" / "keep.txt").read_text(), "legacy\n")

        # Modify all 8 DBus keys after install then roll back with --restore-dbus
        original = json.loads(self.db.read_text())
        mutated = {k: ("changed-" + k) for k in DEFAULT_KEYS}
        db = json.loads(self.db.read_text())
        db.update(mutated)
        self.db.write_text(json.dumps(db))
        r = subprocess.run(["/bin/sh", str(ROOT / "rollback.sh"), "--restore-dbus"],
                           env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("rolled_back", r.stdout)
        self.assertIn("restored_dbus", r.stdout)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho original\n")
        self.assertNotIn("#fss_shunt_guard#", self.cron.read_text())
        self.assertIn("#other#", self.cron.read_text())
        self.assertTrue((self.dest / "monitor.sh").exists())  # files kept for forensics/rollback base
        db2 = json.loads(self.db.read_text())
        for key in DEFAULT_KEYS:
            self.assertEqual(db2.get(key), original.get(key), key)
        self.assertIn("start", (self.root / "legacy.log").read_text())

    def test_plain_rollback_keeps_dbus_untouched(self):
        r = subprocess.run(["/bin/sh", str(ROOT / "install.sh")], env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        mutated = {k: ("changed-" + k) for k in DEFAULT_KEYS}
        db = json.loads(self.db.read_text())
        db.update(mutated)
        self.db.write_text(json.dumps(db))
        r = subprocess.run(["/bin/sh", str(ROOT / "rollback.sh")], env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        db2 = json.loads(self.db.read_text())
        for key in DEFAULT_KEYS:
            self.assertEqual(db2.get(key), mutated[key], key)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho original\n")
        self.assertNotIn("#fss_shunt_guard#", self.cron.read_text())
        self.assertIn("start", (self.root / "legacy.log").read_text())

    def test_install_registration_failure_restores_hook_and_cron(self):
        r = subprocess.run(["/bin/sh", str(ROOT / "install.sh")],
                           env=self.env({"MOCK_CRU_FAIL": "1"}), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("schedule registration failed", r.stderr)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho original\n")
        self.assertNotIn("#fss_shunt_guard#", self.cron.read_text())

    def test_rollback_restore_dbus_without_backup_fails(self):
        r = subprocess.run(["/bin/sh", str(ROOT / "rollback.sh"), "--restore-dbus"],
                           env=self.env(), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no dbus backup found", r.stderr)

    def test_install_refuses_when_destination_or_tag_exists(self):
        self.dest.mkdir()
        r = subprocess.run(["/bin/sh", str(ROOT / "install.sh")], env=self.env(), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("destination exists", r.stderr)
        self.dest.rmdir()
        self.cron.write_text(self.cron.read_text() + "*/5 * * * * x #fss_shunt_guard#\n")
        r = subprocess.run(["/bin/sh", str(ROOT / "install.sh")], env=self.env(), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cron tag", r.stderr)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho original\n")


if __name__ == "__main__":
    unittest.main()
