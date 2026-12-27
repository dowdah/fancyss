# GCloud 独立分流和故障切换

适用于此仓库验证过的 fancyss 3.6.8、模式 7、节点存储 schema 2、Xray 热重载。GCloud 使用原生自定义规则合集 `custom_gcloud_iap`（存储在 `ss_basic_shunt_custom_presets`），由规则 `gcloud_iap`（`source:"builtin"`、`preset:"custom_gcloud_iap"`）在 Google AI 之前精确匹配以下域名。它与全局节点分别保存，影响所有使用此分流的 LAN 设备，包括生图和 Qwen 的 IAP。已有 TCP 连接不会自动迁移。

- `tunnel.cloudproxy.app`
- `mtls.tunnel.cloudproxy.app`
- `compute.googleapis.com`
- `iap.googleapis.com`

使用 fancyss 原生自定义合集后，在 Web UI 中编辑并保存规则不会覆盖 `custom_gcloud_iap` 域名（旧版行内 `source:"custom"` 会被 3.6.8 Web UI 默认改成内置 `ai` 合集）。切换或迁移规则时会同步填充 `target_node_identity`，避免订阅重排节点 ID 时错位。OAuth、Google 登录以及其他 Google AI 流量保持原规则。路由器不需要 Mac、树莓派、GCP 密钥或运行中的 VM。Mac 的补充测量只使用本机已有的 GCloud 身份和 SSH 主机校验。

## 路由器策略

- `cru` 每小时第 1、11、21、31、41、51 分运行一次 `monitor.sh auto`。单实例锁防止重叠。健康时约每 30 分钟轮测一名候选（自动跳过退避期内的连续失败节点）。候选从当前节点顺序动态读取，已有 AnyTLS 只使用核对过配置的本地 SOCKS 端口，未加载的节点用 node-tool 生成有效配置，在私有临时目录运行一次性回环客户端。
- `quality.sh` 经对应节点优先探测 Google 目标：连续 2 次 `tunnel.cloudproxy.app`（`iap1`/`iap2`）、`mtls.tunnel.cloudproxy.app`（`mtls`）、`compute.googleapis.com`（`compute`），均允许 HTTP 200 或 404；再用 `dl.google.com` 384 KiB Range 请求校验 HTTP 206 与字节数（`gdown`）；最后向 `speed.cloudflare.com/__up` 上传 384 KiB 合成数据（`up`）作为辅助指标。每项限时 10 秒并记录 `timeout`/`tls_eof`/`connect`/`http_*` 分类。任一 Google 探测失败返回 `1`（硬故障）；全部 Google 探测通过但仅辅助 `up` 失败返回 `3`（软劣化）。
- **硬故障与慢速劣化 SLO**：在役节点硬故障（`rc=1`）连续 2 轮触发 `failover`（相邻切换至少间隔 10 分钟）；软劣化（`rc=3`，或 Google 探测 `> 2s` / 384 KiB 传输 `> 4s` / 综合分 `> 20000`）连续 3 轮触发 `upgrade`（相邻切换至少间隔 30 分钟，且候选节点综合分需比当前快至少 35%）。资源或配置跳过（`rc=2`）**保留**现有失败/慢速计数，不再误清零。
- **候选排序与退避**：支持可选的 `/jffs/scripts/gcloud-shunt/policy.conf`（`PREFER_IDS`、`EXCLUDE_IDS`、`SLOW_STREAK_NEED`、`UPGRADE_MIN_GAIN_PCT`、`UPGRADE_COOLDOWN`、`SLO_MAX_BULK`、`SLO_MAX_GOOGLE`、`SLO_MAX_SCORE`）。同一候选连续硬失败 2/3 次进入 2/6 小时指数退避。入选需现场连过 2 轮严格 SLO，曾被隔离的节点需连过 5 轮。切换前复查旧出口，已恢复或跳过时取消。
- **分级内存门槛**：复用已加载本地 SOCKS 探测当前/候选节点时仅要求可用内存 `>= 24 MiB`；需要临时拉起 `gc-anytls` 探测未加载节点时仍要求 `>= 48 MiB`（启动后 `>= 40 MiB`）。仅支持可独立生成的 AnyTLS 出站，跳过 VLESS 等需要额外拉起第二个 `xray` 核心的节点。运行态记录和分数在 RAM，重启后清零；异常、失败、切换与 `anytls_guard` 回收事件会额外追加至 `/jffs/scripts/gcloud-shunt/events.log`（保留最近 100 行）。
- `router.sh` 支持 `status`、`stamp`、`install`、`migrate`、`switch`、`remove`。同时备份并事务性修改 `ss_basic_shunt_custom_presets` 与 `ss_basic_shunt_rules`，同步维护 `target_node_identity`。切换/迁移至新节点后通过本地回环复测（新拉起 `anytls-zig` 后允许 1 次 2 秒稳定重试）；任一校验失败自动回滚两个 dbus 键。

## `anytls-zig` 守护与内存回收

`anytls_guard.sh` 在 `boot.sh watch` 与 `monitor.sh` 启动时自动调用（持 `/var/lock/fancyss.lock` 执行，避免与热重载并发冲突）：

- **崩溃秒拉**：`ss_basic_enable=1`、`ss_basic_mode=7` 且 `/tmp/anytls_shunt.json` 非空但 `anytls-zig` 进程缺失时，即使处于 `hold` 也会立即调用 `fss_shunt_start_anytls_sidecar` 拉起并校验全部本地 SOCKS 监听就绪。
- **分级 RSS 回收**（`hold` 或 `webtest.lock` 期间跳过，默认 30 分钟冷却）：夜间闲时窗口（默认 `04:00`）若 `VmRSS >= 64 MiB` 或（`MemAvailable < 60 MiB` 且 `VmRSS >= 32 MiB`）执行一次温和回收；任意时段若 `VmRSS >= 96 MiB` 或（`MemAvailable < 36 MiB` 且 `VmRSS >= 48 MiB`）立即应急回收，防止内核 OOM Kill。

## 开机注册与自检

`services-start` 调用 `/bin/sh /jffs/scripts/gcloud-shunt/boot.sh`。脚本在后台启动单实例守护进程，不阻塞路由器开机。它等待 crond 和任务目录就绪，核对计划、命令和唯一标签，写入后回读。启动前 5 分钟每 20 秒检查一次，之后每 120 秒检查一次并顺带运行 `anytls_guard.sh check`。正常检查只读，丢失或重复时只重建 `fss_gcloud_quality`。

在路由器上用 `cat /tmp/fss-gcloud-quality/watch.pid` 核对守护进程，用 `grep 'gcloud-shunt:' /tmp/syslog.log | tail` 查注册与守护事件。批量传输前可在没有进行中巡检时执行 `mkdir -p /tmp/fss-gcloud-quality && touch /tmp/fss-gcloud-quality/hold`，期间每轮只检查当前规则和经已加载节点发出的 IAP HEAD 请求，记录 `held`，跳过批量测速、主动 RSS 回收与切换；移除标记或重启后恢复。

## 操作与回退

```sh
D=/jffs/scripts/gcloud-shunt
/bin/sh "$D/router.sh" status
/bin/sh "$D/anytls_guard.sh" status
cru l | grep fss_gcloud_quality
tail -20 /tmp/fss-gcloud-quality/history
cat /tmp/fss-gcloud-quality/active
cat "/tmp/fss-gcloud-quality/test.$(cat /tmp/fss-gcloud-quality/active)"
```

旧版行内 `source:"custom"` 规则升级后可执行 `/bin/sh "$D/router.sh" migrate` 无感迁移至 `custom_gcloud_iap`（保持 `xray` PID 不变）。如需跨重启暂停，在没有进行中巡检时执行 `touch "$D/disabled" && cru d fss_gcloud_quality`。永久停用时同时从 `/jffs/scripts/services-start` 删除单行 `/bin/sh /jffs/scripts/gcloud-shunt/boot.sh`。执行 `/bin/sh "$D/router.sh" remove` 可只删除 `gcloud_iap` 规则与 `custom_gcloud_iap` 合集。回退至历史脚本可使用 `/jffs/scripts/gcloud-shunt/backup-*`（内含旧脚本及 `shunt_rules.before.b64` / `custom_presets.before.b64`）。排障时不要输出节点配置、令牌、完整 dbus 或 SSH 参数。

## Mac 补充验证

`install_watch.py watch --router 用户@网关 --studio 工作台目录` 安装用户级 LaunchAgent `com.local.gcloud-iap-check`。每 120 秒核对家庭默认网关、是否处于本机 `utun`（如 Clash TUN 接管 `tunnel.cloudproxy.app` 时记录 `local_tun` 跳过误报）和工作台模式。工作时验证 SSH 主机密钥后查看路由标签，检测到变化就更新工作台 `gcloud-route` 标记。每约 10 分钟最多做一次直接的真实 G4 双向验证，先查电源，只在 `RUNNING` 时通过独立 IAP SSH 向 `cat` 发送 384 KiB 随机字节并逐字节核对。异常时在 `~/.local/share/fss-gcloud/status.json` 的 `detail` 字段记录首行脱敏摘要，恢复后自动清除。

## 2026-12-26 改造与验收

- 备份至 `/jffs/scripts/gcloud-shunt/backup-20261226-002132`（保留旧脚本与 rules/presets b64 快照）。
- `router.sh migrate` 将 `gcloud_iap` 迁移为原生 `custom_gcloud_iap`（4 个域名，同步 `target_node_identity`），保留 `ai_preserved (AI -> proxy10)`、`google_ai (proxy13)`、`docker_hub_pull (proxy9)`、`cm_recording_body (DIRECT)`；`xray` PID `6162` 未变，模拟 Web UI 保存后 `custom_gcloud_iap` 与 4 个域名完整保留。
- 切换 `gcloud_iap` 至预加载的 `proxy8`（`TW-A-ANYTLS-1.0倍率`，`policy.conf` 配置 `PREFER_IDS="8 7 9 6 10 11"`）；切换期间 `xray` PID `6162` 与 `anytls-zig` PID `28561` 均未重启。`anytls_guard.sh status` 报告 `state=alive pid=28561 rss_kb=10404 mem_kb=129440 threads=51`；`boot.sh watch` 运行中（PID `31800`）。
- 修正 BusyBox `crond` 不支持的 `0 6 * * 7`（`#ssnodeupdate#`）为 `0 6 * * *`（保留 `ss_basic_node_update_day=7`，因 fancyss 以 `7` 表示每日）。
- 本地 `python3 -m unittest discover -s tests -v` 全部 46 项通过；同步更新 Mac 伴随脚本 `~/.local/share/fss-gcloud/`。
- 受控 G4 在线验收（初始 `TERMINATED`，测试后立即关机并确认 `FINAL_G4_STATUS=TERMINATED`）：经路由器 `proxy8` 连续 3 轮真实 384 KiB IAP 往返全部通过（`1.044s` / `0.836s` / `6.935s`）；Mac 直经路由器 `en0` 验证 `describe=2.164s`、`result=ok`、`1.048s`。

## 2026-12-19 验收（历史）

4 个 GCloud 域名均命中 10，Google AI 与 OAuth 仍为 5，Docker 为 3。20 个节点首轮 16 通过、3 失败、1 因内存跳过。6、10、11 各追加两轮通过。定时执行已验证。
