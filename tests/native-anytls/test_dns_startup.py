"""Verify the real apply_ss ordering with isolated listener and DNS fixtures."""

import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_reliab2 import CORE, function


class DnsStartupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "xray.json").write_text("{}\n")

    def apply(self, *, running=False, hot=False, switched=False, port="0", plan="2",
              airport_override=False, ip_node=False, xray_ok=True, airport_ok=True):
        funcs = (
            "select_dns_runtime_plan", "apply_ss",
        )
        script = "".join(function(CORE, name) for name in funcs)
        script = script.replace("/koolshare/ss/xray.json", str(self.root / "xray.json"))
        noops = """
            fss_require_base_dns fss_require_shunt_lib ss_pre_stop stop_status
            remove_ss_trigger_job remove_ss_reboot_job restore_conf
            flush_iptables flush_ipset kill_cron_job prepare_system resolv_server_ip
            load_module creat_ipset create_dnsmasq_conf add_white_black
            get_proxy_server_ip load_iptables auto_start write_cron_job set_ss_reboot_job
            write_numbers finish_start ss_post_start check_status fss_airport_bootstrap_sync dbus
        """
        script += "\n".join(f"{name}() {{ :; }}" for name in noops.split())
        script += f"""
root={shlex.quote(str(self.root))}
trace() {{ printf '%s\\n' "$*"; }}
echo_date() {{ :; }}
set_default() {{ [ -n "${{!1}}" ] || printf -v "$1" '%s' "$2"; }}
fss_get_current_node_id() {{ echo {10 if switched else 9}; }}
fss_shunt_get_default_node_id() {{ echo {10 if switched else 9}; }}
fss_shunt_get_effective_default_target() {{ echo {10 if switched else 9}; }}
fss_shunt_rules_json_resolved() {{ echo '[]'; }}
fss_airport_bootstrap_sync_retry() {{
    trace "airport-preflight $(cat "$4")"
    return {int(not airport_ok)}
}}
fss_airport_special_active_labels_by_plan() {{ {'echo fixture' if airport_override else ':'}; }}
fss_runtime_nodes_mark() {{ trace "owner $1"; }}
fss_runtime_nodes_publish() {{ trace 'publish'; }}
fss_shunt_record_anytls_applied() {{ :; }}
fss_shunt_loaded_node_ids() {{ echo 9; }}
proxy_is_listening() {{ return {int(not running)}; }}
shunt_hot_restart_eligible() {{ return {int(not hot)}; }}
shunt_configs_equivalent() {{ cmp -s "$1" "$2"; }}
get_runtime_proxy_mode() {{ echo 7; }}
should_bootstrap_dns_before_proxy() {{ return {int(ip_node)}; }}
creat_shunt_json() {{ {'echo other > "$root/xray.json"' if switched else ':'}; }}
fss_shunt_start_runtime_artifact_helpers() {{ trace helpers; }}
restart_dnsmasq() {{ trace dnsmasq; }}
refresh_current_node_server_ip_runtime() {{ trace observe-node; }}
kill_process() {{ trace 'stop-proxy'; }}
shunt_xray_socks_pid() {{ echo 88; }}
wait_for_shunt_xray_socks() {{ trace "reuse-xray $1"; return {int(not xray_ok)}; }}
start_xray() {{ trace "start-xray $1"; return {int(not xray_ok)}; }}
stop_shunt_business_smartdns() {{ trace stop-business-dns; }}
start_dns_x() {{ trace "start-dns $1"; }}
close_in_five() {{ trace failed; exit 1; }}
netstat() {{ echo 'tcp 0 0 127.0.0.1:23456 0.0.0.0:* LISTEN 88/xray'; }}
ss_basic_mode=7
ss_basic_status={int(running)}
ss_basic_dns_plan={shlex.quote(plan)}
ss_basic_dns_serverx={shlex.quote(port)}
apply_ss
"""
        result = subprocess.run(["bash"], input=script, text=True, capture_output=True, timeout=8)
        return result.returncode, result.stdout.splitlines()

    def test_cold_airport_start_waits_for_xray_before_business_dns(self):
        status, events = self.apply(airport_override=True, plan="1")
        self.assertEqual(status, 0)
        self.assertEqual(events, [
            "airport-preflight 9", "owner pending", "dnsmasq", "helpers",
            "start-xray 1", "stop-business-dns", "start-dns 2", "observe-node", "publish",
        ])

    def test_restart_and_switch_keep_two_dnsmasq_reloads(self):
        for switched in (False, True):
            with self.subTest(switched=switched):
                (self.root / "xray.json").write_text("{}\n")
                status, events = self.apply(running=True, hot=True, switched=switched)
                self.assertEqual(status, 0)
                self.assertEqual(events, [
                    f"airport-preflight {10 if switched else 9}", "owner pending",
                    "dnsmasq", "dnsmasq", "helpers",
                    *(["stop-proxy", "start-xray 1"] if switched else ["reuse-xray 88"]),
                    "stop-business-dns", "start-dns 2", "observe-node", "publish",
                ])
        (self.root / "xray.json").write_text("{}\n")
        status, events = self.apply(running=True)
        self.assertEqual(status, 0)
        self.assertEqual(events.count("dnsmasq"), 2)
        self.assertLess(events.index("stop-proxy"), events.index("start-xray 1"))
        self.assertLess(events.index("start-xray 1"), events.index("start-dns 2"))

    def test_normal_ip_node_does_not_need_early_dnsmasq(self):
        status, events = self.apply(ip_node=True)
        self.assertEqual(status, 0)
        self.assertEqual(events, [
            "airport-preflight 9", "owner pending", "helpers", "start-xray 1",
            "dnsmasq", "stop-business-dns", "start-dns 2", "publish",
        ])

    def test_other_dns_paths_keep_early_start_for_hostname(self):
        for port, plan in (("1", "2"), ("0", "1")):
            with self.subTest(port=port, plan=plan):
                status, events = self.apply(port=port, plan=plan)
                self.assertEqual(status, 0)
                self.assertLess(events.index(f"start-dns {plan}"), events.index("start-xray 0"))
                self.assertEqual(events.count("observe-node"), 1)
                self.assertNotIn("stop-business-dns", events)

    def test_no_business_dns_or_receipt_if_xray_does_not_listen(self):
        for hot in (False, True):
            status, events = self.apply(running=hot, hot=hot, xray_ok=False)
            self.assertEqual(status, 1)
            self.assertEqual(events[-1], "failed")
            self.assertFalse(any(event.startswith("start-dns") for event in events))
            self.assertNotIn("publish", events)

    def test_airport_preflight_failure_keeps_current_services(self):
        status, events = self.apply(running=True, switched=True, airport_ok=False)
        self.assertEqual(status, 75)
        self.assertEqual(events, ["airport-preflight 10"])

    def test_wait_ignores_other_pids_and_non_loopback_listeners(self):
        pid_func = function(CORE, "shunt_xray_socks_pid")
        wait_func = function(CORE, "wait_for_shunt_xray_socks")
        script = pid_func + wait_func + """
usleep() { :; }
netstat() {
    echo 'tcp 0 0 0.0.0.0:23456 0.0.0.0:* LISTEN 77/xray'
    echo 'tcp 0 0 127.0.0.1:23456 0.0.0.0:* LISTEN 78/other'
    echo 'tcp 0 0 127.0.0.1:23456 0.0.0.0:* LISTEN 88/xray'
}
! wait_for_shunt_xray_socks 77 && ! wait_for_shunt_xray_socks 78 &&
    wait_for_shunt_xray_socks 88
"""
        result = subprocess.run(["bash"], input=script, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
