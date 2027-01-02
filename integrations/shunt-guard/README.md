# shunt-guard：全分流规则同地区自动切换与质量守护

适用于本仓库验证过的 fancyss 3.6.8（HND / Schema 2 / `ss_basic_mode=7` / Xray 热重载），面向 512 MiB 无 Swap 路由器。纯 POSIX `sh + jq + awk + curl-fancyss`，不新增二进制依赖，绝不读取或输出节点凭据。

- 本地仓库目录：`integrations/shunt-guard/`
- 路由器部署路径：`/jffs/scripts/shunt-guard/`
- 与 `integrations/gcloud/` 的关系：旧目录、旧 cron 标签 `fss_gcloud_quality` 与 Mac 侧 `watch.py` / `probe.py` / `inspect.sh` **保持原样不动**；`shunt-guard` 以独立状态目录 `/tmp/fss-shunt-guard` 和独立 cron 标签 `fss_shunt_guard` 并轨运行，可随时回滚。

## 文件

| 文件 | 职责 |
|---|---|
| `policy.json` | 地区池、目标策略、SLO、评分、夜间迁回、防抖、不变量（静态配置，所有目标初始 `mode: "observe"`） |
| `lib.sh` | 共享路径/环境覆盖、状态文件、日志裁剪（`history` 100 行，持久 `events.log` 200 行；`sg_hist` 仅写 RAM 历史）、时间窗与版本门禁 |
| `catalog.sh` | 调 `node-tool list --format json --effective` + 读取 `xray.json` 已加载本地端口，输出无凭据节点清单 `catalog.json`（`region / tier / rate / probeable / excluded / loaded_port`） |
| `probes.sh` | 单本地 SOCKS 端口探测：`fast`、`google_light`、`ai_light`、`docker_light`、`default_full`、`docker_full`、`iap_head`、`iap_full`、`held`；输出各 leg 与 `result <rc> <score> <status>` |
| `probe_runner.sh` | 串行单实例探测沙箱：支持可选 `[passes]` 在同一次 `probe-anytls` 派生中连续完成多轮准入并输出最差分；已加载 AnyTLS 复用经核对配置的 `anytls-zig` 端口；未加载节点按内存门禁拉起私有一次性 `probe-anytls`（端口 `39672`，与旧 `gcloud` 的 `39671` 错开以支持 Phase 1 并用；退出/信号 `trap` 强制清理）；VLESS 等非 AnyTLS 一律 `rc=2` 跳过 |
| `policy_eval.sh` | 两阶段状态机与计划生成：Phase 1 探测全部活跃目标，Phase 2 按优先级执行候选准入；订阅漂移 vs Web UI 人工切线、四级地区池、非对称逃生评分、双端 64 MiB 未加载预检、自适应轻检升档、防抖、单批未加载上限裁剪、`plan.tsv` 与 `pending` |
| `commit.sh` | 8 键 DBus 事务：持 `fancyss.lock`、锁内双 `hold` 检查、TOCTOU Stamp、单次批量改写、单次 `ss_config.sh start_shunt_hot`、后验核对、`rc=2`/`rc=75`/后验失败全量回滚 |
| `monitor.sh` | 入口：`auto` / `observe` / `plan` / `status` / `probe`；单实例锁、顶部固定 `tick` 防止跨分钟漂移、门禁、`hold` 轻量降级、调用守护 |
| `anytls_guard.sh` | `anytls-zig` 崩溃秒拉、夜间 `03–04` 温和回收（`40 MiB` RSS）、全时段 RSS/内存红线应急回收（`72 MiB` RSS / `44 MiB` MemAvailable w/ `40 MiB` min RSS）与安全陈旧 `webtest.pid` 检测 |
| `boot.sh` | 读取 `policy.json` 的 `schedule.cron_minutes`，维护唯一 cron 标签 `#fss_shunt_guard#`，`watch` 每 120s 复检并调用 `anytls_guard.sh check` |
| `install.sh` / `rollback.sh` | 灰度安装（备份 `services-start`、8 个 DBus 键快照、可选写入错峰分钟）与一键回退（恢复 `services-start`/cron，可选 `--restore-dbus`） |

## 已确认策略（默认 `policy.json`）

1. **`gcloud_iap` 地区池**：`region_pool_mode: "shared"`，无主地区限制。优先复用 `reuse_regions_from`（`default / ai_preserved / google_ai / docker_hub_pull`）的 `primary_regions + fallback_regions` 并集（现网即 `JP / US / TW / SG`，`HK` 进入 `deny_regions`），按倍率权重与已加载 10% 折扣择优；探测仍固定使用 Google IAP 口径：全检档 `iap_full`（含 384 KiB 下载/上传），轻检档 `iap_head`（仅 `tunnel.cloudproxy.app` + `compute.googleapis.com` 可达性）。
2. **夜间低倍率主动迁回**：开启。`night_migrate`：`02:00–05:00`（本地时间，左闭右开），每目标在役节点连续 `healthy_ticks>=2` 轮健康、距上次切换 `>= 3600s`、距上次夜间迁回 `>= 21600s`，候选必须属于该目标 Tier 1 且倍率严格更低，准入连过 2 轮，且有效成本 `E` 至少改善 `15%`；清空 `slow_streak` 的劣化节点不会被当作健康节点迁回。`gcloud_iap` 在共享池内同样生效。
3. **巡检节拍**：5 分钟混合错峰 `1,6,11,16,21,26,31,36,41,46,51,56`（避开 `airport-node-dns.sh` 的 `:00/:10`）。每组第一个分钟为全检档（`gcloud_iap` 活跃节点 `iap_full`），第二个为轻检档（`iap_head`）。`boot.sh` 直接读取 `schedule.cron_minutes`；Phase 1 与旧 `fss_gcloud_quality`（`:01,:11,...`）共存时，安装可用 `SG_CRON_MINUTES=3,8,13,18,23,28,33,38,43,48,53,58` 错开。
4. **安全默认**：`global.default_mode` 与全部目标（含 `gcloud_iap`）初始均为 `observe`。`observe` 只探测、只写 RAM 状态与 `recommend ...` 日志，**不产生可执行计划、不写任何 DBus 键**；`commit.sh` 还会再次按 `policy.json` 过滤非 `auto` 目标。

## 探测口径与退出码

| Profile | Legs | 通过条件 | SLO 软劣化 |
|---|---|---|---|
| `fast` | `g204_1`、`g204_2`（`gstatic/generate_204`，`g204_1` fail-fast），失败时补 3s `cp204` 诊断 | HTTP 204 | 单 leg `>2.0s` 或 `Q>8000` |
| `google_light` | `fast` + `gai`（`generativelanguage.googleapis.com/`） | 200 或 404 | 单 leg `>2.5s` 或 `Q>10000` |
| `ai_light` | `fast` + `openai`（`api.openai.com/v1/models`） | 200 或 401（403 视为地区拒服硬失败） | 同上 |
| `docker_light` | `fast` + `docker`（`registry-1.docker.io/v2/`） | 200 或 401 | 同上 |
| `default_full` | `g204_1`（fail-fast）、`g204_2`、`gdown`（Range 384 KiB，`--connect-timeout 4 --max-time 8`），仅 `gdown` 错误/超时/短读时触发 `cfdown`（256 KiB，`--max-time 6`）兜底 | `gdown` HTTP 206/393216 B；`cfdown` HTTP 200/262144 B | `ttfb>2.0s` / `body_eq>1.6s` / `tot_eq>2.5s` / `Q>10500`；`code=206/200 && dl>0` 超时按已下字节估速返 `rc=3` |
| `docker_full` | `g204_1`（fail-fast）、`docker`、`gdown` + 同上错误触发 `cfdown` 兜底 | `docker` 200/401 + 同上 | `max_leg=2.5s` / `ttfb>2.0s` / `body_eq>1.6s` / `tot_eq>2.5s` / `Q>11500` |
| `iap_head` | `iap1`、`compute` | 200 或 404；仅硬故障判定，不更新大包评分 | 无 |
| `iap_full` | `iap1`、`iap2`、`mtls`、`compute`、`gdown`（Range 384 KiB）、`up`（384 KiB 上传，辅助） | 同 `integrations/gcloud/quality.sh` | Google `>2.0s` / 传输 `>4.0s` / `Q>20000`；仅 `up` 失败 `+30000` 返 `rc=3` |
| `held` | `HEAD tunnel.cloudproxy.app/` 单请求 | 仅诊断，不阻断 | — |

- `Q`：`fast = int(1000*(g1+3*g2))`；`*_light = int(1000*(g1+2*g2+2*svc))`；`default_full = int(1000*(g1+2*g2+dl_ttfb+5*body_eq))`（`docker_full` 用 `docker` 替换 `g2`）；`iap_full = int(1000*(3*gdown+3*up+2*max(iap1,iap2)+mtls+compute))`（`up` 失败时含 `+30000`）。
- `probes.sh` 保留 `curl -w` 输出，对 `default_full`/`docker_full` 区分 Google 源站 HTTP 错误（`404/410/429/5xx` + `cfdown` 正常 → `0 pass_fallback`）、Google 单家超时/失败（`cfdown` 正常 → `3 degraded_gdown` + `+8000`）、部分下载超时（`code=206/200 && dl>0` → `3 degraded`）与双 CDN 传输全挂（`1 failed`）。`default` 稳态配置 `probe_profile="default_full"` / `light_probe_profile="fast"`，`max_failover_rate=2.0`。
- `probes.sh` / `probe_runner.sh` 退出码：`0` 严格通过，`1` 硬失败，`2` 资源/配置/能力跳过，`3` 软劣化。

## 评分、分级与状态机

- 倍率系数 `M(rate) = clamp(0.75 + 0.35*rate, 0.75, 2.50)`；有效成本 `E = int(Q * M(rate) * (0.90 if loaded else 1.00))`；节点评分按 `(identity, profile)` 分别存储，过期为 `score_ttl_sec=10800`（3h）。
- **非对称 SLO 逃生评分（`upgrade`）**：排序与 `night_migrate` 仍用 `E`；但当在役节点已违约时，`E_cand,esc = int(Q_cand * (1.0 + 0.20*max(0, rate-1.0)) * (0.95 if loaded else 1.00))` 对比违约节点原始分 `Q_cur`，Tier 1 需改善 `>=25%`（`upgrade_min_q_gain_pct`），备选常规 Tier 2 需改善 `>=30%`（`upgrade_fallback_min_q_gain_pct`）；若候选倍率严格更低，也可通过原 `E` 改善 `35%` 条件。
- 候选四级重排：Tier 1 主池（共享池模式下为复用池）常规低倍率；Tier 2 备选地区常规（开启 `upgrade_allow_fallback_normal` 时可兜底 `upgrade`，`default`/`ai_preserved`/`docker_hub_pull` 已启用）；Tier 3 同区高倍率/测试应急（仅 failover）；Tier 4 备选地区兜底（仅 failover）；同级按 `E` 升序，其次已加载优先、倍率、ID。`repatriate / night_migrate` 只允许 Tier 1。
- **订阅漂移 vs 人工切线**：规则 `target_node_identity` 与目录不一致时按 identity 反查新 ID，**仅当新节点仍属该目标合法池（`classify_tier != 0`）时才生成 `reconcile`（不记失败）**；identity 已不存在时：若 `target_node_id` 仍是目录内合法节点、且旧 identity 形如 6–12 位十六进制（fancyss 旧截断 MD5 影子），按同 ID `reconcile` 刷新影子（`legacy_shadow`），否则或落到非法池（如被拒地区/超倍率）立即 `failover`；identity 为空则生成同 ID `reconcile` 补齐影子字段。节点排除项读取 `global.exclude_identities` / `global.exclude_name_regex`（兼容 `parser.*` 旧位置）。规则指向的 ID/identity 与上次记录的 active 不同（且规则自身一致）判定为 Web UI 人工切线：重置失败/劣化计数、清除应急标记与归位退避、更新 `last_switch` 与 `night_last_switch`，不强行切回。
- **轻检档口径与自适应升档**：`light` 轮的轻检通过（`iap_head` / `fast`）不清除全检档累积的 `fail_streak/slow_streak` 与 `hard_streak/backoff_until`，也不触发 `repatriate / upgrade / night_migrate`；开启 `light_promote_on_slow=true` 后，当目标 `slow_streak>=1` 时仅该目标在下一次 `light` 轮临时升档为全检 profile，使连续 3 轮劣化在约 10 分钟内完成确认。
- **故障切换**：连续 `fail_streak>=2` 且距上次目标切换 `>=600s`；候补通过 `probe_runner <id> <profile> <passes>` 单次派生完成连续 2 轮（隔离/宽限期内 3 轮，过期超过 `quarantine_probation_sec=7200s` 自动清零，准入通过即刻清零）严格通过并取最差（max）分；`rc=2` 不隔离并继续尝试下一候选，硬失败候补隔离 `1800s`；切换前复检原节点，恢复（`rc=0`）或资源跳过（`rc=2`）则取消；切到非 Tier 1 时记录 `emergency_auto=1/emergency_since`。
- **劣化升级**：连续 `slow_streak>=3` 且距上次切换 `>=1800s`；`upgrade` 通过上述 `E_cand,esc` 校验，落地非 Tier 1 时同样设置 `emergency_auto=1/emergency_since` 并触发回弹退避检测；复检遇 `rc=1` 继续切换（保留 `ccur` 并标注 `;recheck_rc1`），遇 `rc=0` 仅把 `slow_streak` 减至 `need-1`（防震荡清零），遇单候选收益不足则 `continue` 试下一候选；旧节点冷却 `degrade_cooldown_sec=1800s`。
- **未加载双端预检与单批上限**：`mem_unloaded_commit_min_kib=65536`（64 MiB）同时在 `policy_eval.sh`（零成本前置过滤，不消耗 `tried` 计数）与 `commit.sh` 生效，可用内存位于 `49–63 MiB` 时直接跳过未加载候选并无缝回落到已加载节点；未加载升级冷却 `anytls_restart_upgrade_cooldown_sec=3600s`；`plan.tsv` 额外按 `max_unloaded_per_batch=1` 裁剪不同未加载目的节点（多目标切向同一节点去重算 1 个）。
- **应急归位**：`emergency_auto=1` 且持续超过有效 `repatriate_after_sec`（基础 `3600s`，2h 内再次退回应急则翻倍至 `7200/10800s`，稳居 Tier 1 满 `21600s` 或 `night_migrate` 后复位）、当前不在 Tier 1 时，选 Tier 1 候选连过 `max(2, repatriate_healthy_ticks=3)` 轮且须满足 `Q <= 80% * slo.max_score`（`max_score>0` 时生效）；失败后 `repatriate_retry_cooldown_sec=1800s` 后重试且仅写 RAM `history`；若应急节点同时达到 `upgrade` 条件则直接 fall-through 到 `upgrade`。人工切线清除 `emergency_auto`，不会被归位。
- **两阶段评估与调度预算**：Phase 1 先探测全部启用目标并向 RAM `history` 写入 `probe <target> ...` 单行摘要；Phase 2 按 `failover > repatriate > upgrade > night_migrate` 排序执行准入；零成本过滤（内存、重启冷却、夜间倍率）不消耗 `candidate_max_per_tick=3`；`max_tick_seconds=180` 使用单调时钟 `sg_clock`。
- **退避**：节点连续硬失败 2/3/≥4 次退避 `2h/6h/12h`（`global.backoff_sec`）。
- **背景候选游标**：全检档、全部启用目标健康、未处双 `hold` 且 `MemAvailable >= 49152 KiB` 时，每 `candidate_scan_interval_sec=1200s` 按 ID 游标只探测 1 个缺新鲜评分的 Tier 1 候选；仅扫描 rank `<= candidate_scan_max_rank=2` 的轻检 profile（`default_full`/`docker_full`/`iap_full` 不在后台扫描）。
- 计划按 `reconcile(0) > failover(1) > repatriate(2) > upgrade(3) > night_migrate(4)` 排序，依次执行 `max_active_targets=8` 与 `max_unloaded_per_batch=1` 裁剪并记录 `plan_trimmed`。

## 批量事务提交（`commit.sh`）

- 输入：`plan.tsv`（11 列：`priority action target from_id from_ident to_id to_ident to_loaded score_cand score_cur reason`，`from_ident` 为空或非数字目标的 `from_id` 为空时写 `-`）。仅接受 `policy.json` 中 `mode=auto`、目录校验通过、仍在 `fss_node_order` 中的目标。
- 前置门禁：`flock /var/lock/fancyss.lock`、锁内双 `hold` 检查（`$SG_STATE/hold` 与 `$SG_LEGACY_STATE/hold`）、`ss_basic_enable=1`、`ss_basic_mode=7`、`ss_basic_shunt_hot_reload=1`、`ss_failover_enable!=1`、`fss_node_postsave_ids` 为空、版本能力 `>=3.6.8`（版本缺省时以热重载能力为准）、无 `pending` 且 `applied` 存在、无 `webtest.lock`、`xapi-tool routing-list-rule == xray.json`、持锁前后 TOCTOU Stamp（`fss_node_order`、`ss_basic_shunt_rules`、`ss_basic_shunt_default_node`、`fss_node_current`、涉及节点的 `fss_node_<id>`）一致、原生规则与 `required_preset` 校验、`cm_recording_body` 必须保持 `DIRECT` 与 `fss_cm_recording_body_domain` 先于 `fss_internal_proxy_site` 的不变量、活跃目标数 `<= max_active_targets`（默认节点为空时回退 `fss_node_current`）、分级内存（全部目的节点已加载 `>=24 MiB`，否则 `>=64 MiB` `mem_unloaded_commit_min_kib`）。
- 8 个事务键：`ss_basic_shunt_rules`、`ss_basic_shunt_custom_presets`、`ss_basic_shunt_default_node`、`ss_basic_shunt_default_node_identity`、`fss_node_current`、`fss_node_current_identity`、`ssconf_basic_node`、`ss_basic_shunt_rule_ts`。只改写受管规则对象的 `target_node_id` / `target_node_identity` 与 `ss_basic_shunt_rule_ts`；`custom_presets` 只备份不修改；默认目标变更时同步写其余 5 个默认/SOCKS 键。
- 单次调用 `ss_config.sh start_shunt_hot`（关闭锁 FD）。`rc=2`：回滚 8 键并记录 `hot_reload_deferred_rc2`，退出码 `3`；其他非 0（含 `rc=1`、`rc=75`）：回滚并退出 `1`。
- 后验：`live` 一致、未变更路由规则的归一化 `(ruleTag, outboundTag)` 有序序列不变（热重载会重新生成全部 `fss_*_domain` / `fss_*_ip` / `fss_default` 规则，域名/IP 载荷、键顺序与格式差异视为良性；未受管规则新增/删除、未受管规则之间的顺序变化及 `outboundTag` 变化仍会失败）、`xray` PID 不变（`allow_cold_fallback="never"`）、受管规则 outbound 为 `proxy<to>`、默认目标的 `fss_default` / `fss_socks_in` / `fss_internal_proxy_site`（及存在的 `fss_internal_proxy_cidr` / `fss_status_probe` / `fss_dns_udp_relay`）全部为 `proxy<to>`、不变量仍成立、DBus 回读一致、每个切换目标（非同 ID reconcile）经 `probe_runner fast` 回环复测（新拉起 sidecar 允许一次 2 秒稳定重试）；复测 `rc=2` 视为资源跳过（`failed_verify_probe_skipped`，不失败/不隔离），`rc=1` 或其他失败则完整回滚 8 键并重放热重载。任一后验失败都会在清理 `$tx` 前把有界、无凭据的归一化 `(ruleTag, outboundTag)` 差异写入 `$SG_STATE/last_verify_diff`。`rc!=0/2` 的 apply 失败仍把本批非 reconcile 目的节点写入 `nodes/<identity>/quarantine_until = now + 1800s`（`failed_candidate_quarantined`）；后验失败中只有候选自身相关的失败（`rule_outbound_*`、`default_outbound`、`loopback_probe_*`）隔离目的节点，`unmanaged_rules_changed`、`live_mismatch`、`xray_pid_changed`、不变量与 DBus 回读等本地校验失配只回滚不隔离；`rc=2` 只延后不隔离候选。
- `commit.sh` 退出码：`0` 成功或无可执行行，`1` 失败并已回滚，`2` 跳过（锁忙/门禁/Stamp/内存等，无写入），`3` `rc=2` 延后并已回滚。

## 运行态与可观测性

- RAM：`/tmp/fss-shunt-guard/`（`catalog.json`、`plan.tsv`、`targets/<target>/*`、`nodes/<identity>/*`、`history`、`candidate_cursor`、`last_verify_diff`），重启即清空。
- 持久：`/jffs/scripts/shunt-guard/events.log`（最近 200 行；仅切换、回滚、推荐、失败、`anytls_*`、`held` 等事件；`no_healthy_alternate <target> night_migrate|repatriate` 与 `failed_admit <target> <id> rc=3 night_migrate|repatriate` 只写 RAM `history`，不进入 `events.log`）。
- 手动：`/bin/sh /jffs/scripts/shunt-guard/monitor.sh status | observe | plan | probe <id> <profile>`；`plan` 仅对 `mode=auto` 目标生成 `plan.tsv` 预览（不写 pending/DBus、不调用 commit）；`touch /tmp/fss-shunt-guard/hold` 进入轻量只读 `held` 模式（Phase 1 同时尊重旧 `/tmp/fss-gcloud-quality/hold`，可用 `SG_LEGACY_STATE` 覆盖路径）；`touch /jffs/scripts/shunt-guard/disabled` 跨重启停用。
- 共存门禁：`monitor.sh auto` 在仍有任意目标 `mode=auto` 且 `cru l` 含旧 `#fss_gcloud_quality#` 时记录 `legacy_gcloud_conflict` 并退出（不写 DBus）；`observe` 不受影响。
- 测试可覆盖环境：`SG_STATE`、`SG_POLICY`、`SG_XRAY`、`SG_SIDECAR`、`SG_LOCK`、`SG_HOT_STATE`、`SG_PENDING_FILE`、`SG_WEBTEST_LOCK`、`SG_SS_CONFIG`、`SG_NODE_TOOL`、`SG_PROBE_PORT`、`SG_ANYTLS_BIN`、`SG_UPTIME`、`SG_MEMINFO`、`SG_PERSIST_LOG`、`SG_PATH`、`SG_HOUR`、`SG_MINUTE`、`SG_TICK`、`SG_NOW_MS`、`SG_CRON_MINUTES`、`SG_LEGACY_DEST`、`SG_CRONTAB_DIR` 等。

## 本地测试

```sh
python3 -m unittest tests.test_shunt_guard -v
```

覆盖：`sh -n` 全脚本与默认策略校验；20 节点目录解析/VLESS 排除/无凭据；各探测 profile 与参数完整性；已加载/未加载探测沙箱与内存门限；订阅漂移 vs Web UI 人工切线、identity 补齐；`gcloud_iap` 跨区共享池与低倍率+质量+已加载评分；夜间迁回窗口/增益/冷却/防抖；故障/劣化/归位状态机、准入隔离与退避；计划合并与上限裁剪；背景候选游标；8 键备份与 `rc=2`/`rc=75`/后验失败回滚、TOCTOU、门禁与不变量；`monitor` 端到端；`anytls_guard`、`boot`、`install/rollback` 沙箱。

## 相对架构方案的落地调整

- `gcloud_iap` 共享池取其他代理规则 `primary+fallback` 的并集，因此 `DE` 不在共享候选池中；若当前仍在 `DE`（现网 `19`），不会被白天健康检查强行切走，而会在故障或夜间低倍率窗口迁入共享池。若希望把 `DE` 加入候选，可把 `DE` 写入其他目标或 `gcloud_iap.primary_regions`。
- 夜间窗口具体为 `02:00–05:00`（方案未定死时间）；背景候选扫描间隔 `1200s` 为可配置项；节点评分按 `(identity, profile)` 分开存储，避免不同 profile 的 `Q` 口径混用。
- `probe_runner` 复用已加载节点前与 `anytls_shunt.json` 端点逐字段比对，配置漂移时按配置跳过（`rc=2`）；临时探测端口默认改为 `39672`，避免与仍运行的旧 `gcloud` `candidate.sh`（`39671`）冲突。
- `commit.sh` 区分 `rc=2`（退出 `3`，已回滚）与其他失败（退出 `1`，已回滚），并额外校验目的节点仍在 `fss_node_order`。
- `install.sh` 支持 `SG_CRON_MINUTES` 为 Phase 1 错开旧 `fss_gcloud_quality` 分钟；不改动旧目录，备份（`services-start.before`、8 键 `dbus/` 快照、旧 `gcloud-shunt` 文件清单 `gcloud-shunt.manifest`）仅落在新目录 `backup-<ts>/`。

## Phase 1 只读观察部署（需人工确认后执行）

目标：部署 `/jffs/scripts/shunt-guard/`，所有目标保持 `observe`，旧 `gcloud-shunt` 继续运行，零 DBus 写入。

```sh
# 1) 本机校验后，将 integrations/shunt-guard 传到路由器的临时目录（例如 /tmp/shunt-guard-src）
# 2) 路由器上（提前避开巡检与 05:00/06:00 更新窗口）：
SRC=/tmp/shunt-guard-src
/bin/sh -n "$SRC"/*.sh
jq -e '.targets | to_entries | all(.value.mode == "observe")' "$SRC/policy.json"
# 旧 gcloud 在 :01,:11,...；Phase 1 用错峰分钟，避免与其重叠并避开 airport-node-dns :00/:10
SG_CRON_MINUTES="3,8,13,18,23,28,33,38,43,48,53,58" /bin/sh "$SRC/install.sh"
# 3) 核对
D=/jffs/scripts/shunt-guard
grep -n 'shunt-guard' /jffs/scripts/services-start
cru l | grep -E 'fss_shunt_guard|fss_gcloud_quality'
/bin/sh "$D/monitor.sh" status
/bin/sh "$D/monitor.sh" observe
tail -20 "$D/events.log"
ls -la /tmp/fss-shunt-guard/
# 4) 验收（24–48h）：catalog 20 节点 region/tier/rate/probeable 准确；推荐/探测仅在允许分钟运行；
#    单轮耗时 <16s、无残留 probe-anytls、MemAvailable 未恶化；确认 DBus 8 键未发生变化。
# 5) 回滚（任一异常）：/bin/sh /jffs/scripts/shunt-guard/rollback.sh
```

### Phase 2 转 `auto` 前的旧方案交接（需再次确认，不在 Phase 0/1 执行）

在把任何目标改为 `mode: "auto"` 前，先停用旧 `gcloud-shunt` 的调度并保留其目录与备份，否则 `monitor.sh auto` 会以 `legacy_gcloud_conflict` 拒绝执行：

```sh
cru d fss_gcloud_quality
# 停止旧 watch（若存在 /tmp/fss-gcloud-quality/watch.pid 且 cmdline 为 gcloud-shunt/boot.sh）
# 从 /jffs/scripts/services-start 删除旧行 `/bin/sh /jffs/scripts/gcloud-shunt/boot.sh`（先备份该文件）
# 保留 /jffs/scripts/gcloud-shunt/ 与 /jffs/scripts/shunt-guard/backup-*/ 供回退
```

之后在 `policy.json` 逐目标改 `mode: "auto"`（先用 `jq -e` 复核），再等待下一个调度周期。

## Phase C 核心 fancyss 待办（独立于 `integrations/shunt-guard/`）

- `ss_cron.sh:199` 误写 `[ "$ss_basic_node_update_day" = 0 ]`（fancyss 以 `7` 表示每日），导致全量重启后 `#ssnodeupdate#` 被覆写为 BusyBox `crond` 不支持的 `0 6 * * 7`；需在核心仓库改为同时匹配 `7` 和 `0`。
- `ss_shunt_hot_reload.sh:798-813` 与 `ss_config.sh:74` 两层均将 `airport-node-dns.sh` 预检失败 `rc=75` 压扁为 `rc=1`（且未透传 `rc=2`）；后续可在核心脚本透传退出码，使 `commit.sh` 对瞬态 DNS 抖动不误隔离候选。
