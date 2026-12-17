# fancyss 3.6.8 同步准备与验收

本文记录 3.6.6 定制版向官方 3.6.8 同步的准备与现场部署结果。已于 2026-12-17 在 TUF-AX3000_V2（HND ARMv7，内核 4.19.183）完成部署；现场记录见文末，恢复流程见 [rollback.md](rollback.md)。

## 基线与包信息

- 上游版本：hq450/fancyss **3.6.8**，tag `3.6.8`，提交 `f74fb3e28eda145f5f5efb8527e346d31dce5f7c`（2026-12-16 发布）。
- 包型：HND Full，`packages/fancyss_hnd_full.tar.gz`，15,552,917 字节，SHA-256 `d1005a56c786122c13725be491a381d09e7b94032d33a82889da35965c92dfcb`。
- 当前生产：3.6.6 定制版（`163f0ecc…` + 本地补丁）。升级不得修改 `/jffs/f366` 原恢复点。
- 锁定文件：[upstream.lock.json](../upstream.lock.json)。

## 上游主要变化（与本部署相关）

- **DNS**：3.6.7 新增 SmartDNS / ChinaDNS-NG 同方案热重载（失败自动回滚），国外 UDP DNS 统一经 `127.0.0.1:23456` SOCKS5，移除 Xray dokodemo-door 1055–1070 中继，SmartDNS 自定义上游与 ChinaDNS 缓存查看器；3.6.8 新增按节点域名机场 DNS 策略（Clash `proxy-server-nameserver-policy`）、节点域名仅解析 IPv4 开关、华硕路由器 hosts 注入、`asuscomm.com` 不缓存、纯 IP 节点启动卡顿修复。
- **订阅与工具**：`sub-tool v0.1.46`、`node-tool v0.1.43`，订阅解析/过滤/写入进一步下沉；新增「强制安全」选项、关键词保存前正则校验；Clash YAML 与 VLESS XHTTP `download-settings` 修复；VMess/SS/SSR 缓存命中修复；新建/导入节点默认模式 7；新增 `timeout-zig`、`dns_cache_mgr`，`dnsclient` 用 Zig 重写，移除 `isutf8`；打包插件脱敏加固。
- **ACL、规则与界面**：ACL 支持仅 MAC / 仅 IP(CIDR) / IP+MAC，空 ACL 仍表示所有设备走默认策略；Google Play 8 个重定向/校验子域从 `chnlist`/`google-cn` 移除；geosite/geoip 更新；分流规则分类、异常节点提示与弹窗重构。
- **包差异**：新增 `bin/dns_cache_mgr`、`bin/timeout-zig`、`scripts/ss_chinadns_cache.sh`；移除 `bin/isutf8`（官方升级时保留旧共享文件）；`xray`、`anytls-zig`、`smartdns` 主程序不变。目标清单 117 → 119 行；预计安装记录约 110 → 112 项（无熵设备跳过 haveged）；估算 `/jffs` 约 +150 KiB、`/data` 约 +27 KiB，现场以实测为准。

## 本地补丁调整

- 保留：独立 6053 机场 DNS（`patches/airport-dns/preflight.sh`、`ss_runtime_nodes.sh` 与现网 `airport-node-dns*.sh`）、启动顺序补丁（`patches/airport-dns/hot.sh`，函数与日志标记改为 `f368_*` / `F368_*`）、录像 DIRECT 优先级（`patches/recording-routing`）、Wi-Fi Calling 例外（`patches/vowifi-bypass`）、空 ACL 默认策略行为。
- 新增：`scripts/upgrade/prepare.py` 在 `ss/ssconfig.sh` 的 `reload_dns_runtime` 与 `reload_smartdns_cache` 中，当满足 SmartDNS 7913 且存在 `/jffs/scripts/airport-node-dns.sh`（`reload_smartdns_cache` 另要求 `ss_basic_dns_serverx=0`）时，重启 dnsmasq 并等待新进程及 `udp 53 dnsmasq` 监听就绪；否则保留上游 `kill -HUP`。避免保存 DNS 设置或 SmartDNS 快速应用时复现此前记录的 LAN 查询等待。
- 未改动：`ss_shunt_hot_reload.sh` 的 `hot_sync_dns` 补丁与 slice 注入、sidecar 恢复、`priority.jq`、`dns.awk`。Xray SOCKS 入站仍只在 TCP 23456 监听（UDP ASSOCIATE 返回临时 UDP 端口），不增加 `udp 23456` 监听检查。
- 上游机场专属 DNS 为叠加功能，不能替代独立 6053；启用 `ss_basic_node_ipv4_only` 不会约束经 dnsmasq 转给 6053 的节点域名，先保持关闭。

## 升级工具与恢复点

- `upstream.lock.json`、`scripts/upgrade/payload.py` 已指向 3.6.8 与 `.cache/368`；`payload.py` 生成 119 行 `.cache/368/targets`，`prepare.py` 生成 `.cache/368/bundle`。
- `scripts/upgrade/*` 的路径、hook、探针和版本断言统一改为 `/jffs/f368`、`/tmp/f368`、`/tmp/f368-private`、`S95f368-*`、`f368probe` 与 3.6.8；升级前断言仍为 3.6.6:2，`snapshot.sh` 捕获/恢复版本为 3.6.6。
- `acl.sh`：不再依赖 `ss_acl_mac_1` / `ss_acl_mode_1`。`pin`/`session` 通过 `SSH_CONNECTION` 来源的 `br0` 路由与 ARP MAC 计算管理客户端网卡摘要，写入 `/jffs/f368/device` 并比对；`check` 改为校验各链结构（允许空 ACL 与 `-s` / `--mac-source` / IP+MAC 源匹配行，要求源放行在策略前且无重复行）。
- `snapshot.sh`：验证改为核对快照的 `ss_basic_version_local=3.6.6`；恢复仍回到 3.6.6。`guard.sh arm` 要求 3.6.6、`health` 与 `verify.sh`/`trial.sh`/`bench.sh` 要求 3.6.8。
- 测试：`tests/test_upgrade.py` 指向 `.cache/368/bundle`，补充 3.6.8 ACL 三种匹配模式、通用链校验和 DNS 热重载 dnsmasq 重启断言；本地 `python3 -m unittest discover -s tests -v` 共 20 项通过。

## 部署前与现场验收清单（待执行）

现场操作顺序见 [upstream-update.md](upstream-update.md) 的「3.6.6→3.6.8 升级顺序（准备）」。至少确认：

1. 管理来源为 LAN `br0`，`acl.sh pin` 摘要由路由器 ARP 中管理客户端 MAC 加换行计算；现场 ACL 保持为空亦可。
2. 建立独立 `/jffs/f368`；`snapshot.sh capture` 后 `snapshot.sh drill` 输出 `restore_verified`，`guard.sh drill` 输出 `timeout_drill_ok`；旧 `/jffs/f366` 未改动。
3. `install.sh preflight` 两次计划一致：约 112 项记录、10 个 `/data` offload 二进制、无计划外删除；`timeout-zig`、`dns_cache_mgr` 可执行。
4. 冷启动日志出现 `F368_XRAY_READY` 后 `F368_SMARTDNS_READY`；Xray TCP 23456、SmartDNS UDP 7913、airdns UDP 6053、AnyTLS 端点均被对应进程持有。
5. 6053 独立解析与节点域名正常；不要触发在线订阅改写；隔离核对 19 AnyTLS + 1 VLESS 节点 ID、顺序、TLS 与分流引用。
6. 录像 5 项 DIRECT 优先于代理域名规则；Graph/登录走默认出口 11、Google 走 5、Docker 走 3、默认规则落在 11；空 ACL 默认策略与 VoWiFi 规则顺序正确。
7. `verify.sh 0` 通过；`/tmp/etc/fss_hosts` 内容合理；保存 DNS 设置/SmartDNS 快速应用时逐秒 DNS 探测无长时间等待，确认 dnsmasq 重启分支生效。
8. 首次打开 3.6.8 UI、订阅编辑/关键词校验、节点编辑模式、`强制安全`（保持关闭，除非证书已核实）以及 `节点域名仅解析 IPv4`（保持关闭）行为符合预期。
9. 现场实际值核对：`AIRPORT_DNS_ACTIVE`、SmartDNS 上游协议与校验、ACL 行、订阅关键词与 `allow_insecure`、固件皮肤与可用空间；并在完成后更新本页与 [rollback.md](rollback.md)。

## 现场部署记录（2026-12-17）

- 部署前现场检查：版本 3.6.6、状态 1、模式 7、SmartDNS 方案 2、`dns_serverx=0`、IPv6 代理关闭、DNS 劫持开启、热重载开启、ACL 设备行仅默认项（空 ACL）、schema 2；`/jffs` 可用 22,284 KiB、`/data` 3,780 KiB。发现 `anytls-zig` 运行 21 小时后 RSS 87,464 KiB、可用内存仅 46,376 KiB；执行一次 `FSS_FORCE_RESTART=1 ssconfig.sh restart` 后 AnyTLS RSS 降至 1,920 KiB、可用内存 141,300 KiB，配置未变。
- 管理来源与恢复点：`/jffs/f368` 独立建立，`acl.sh pin` 使用 LAN SSH 来源在 `br0` 的 ARP MAC 摘要，`identity.sh` 65 字节；两次 `install.sh preflight` 一致：112 条记录、77 KEEP / 35 WRITE / 0 删除，`PLAN_JFFS_NET_KB=160`、`PLAN_DATA_NET_KB=26`。`snapshot.sh capture` 生成 16,908,976 字节密文，经 SSH 反向端口转发的本机 vault 上传并校验读回摘要一致；`snapshot.sh drill` 输出 `restore_verified files=509 keys=313 links=12`，`guard.sh drill` 输出 `timeout_drill_ok`，两次隔离回放均通过。
- 隔离验证：候选 `node-tool runtime-artifact` 生成 3/5/11 出站，与现网仅端口字段不同；`isolate.sh` 通过 API 增删/规则替换/回滚/不可达拒绝，LAN SOCKS 候选访问 Google/YouTube/Baidu 均 200，隔离 DNS TCP 正常，结束后无残留进程。
- 受控升级：设置 `ss_basic_shunt_hot_reload=0` 后 `guard.sh arm`，`apply.sh` 阶段 `verified→stopping→installing→starting→started→checked` 约 49 秒；版本 3.6.8、112 条安装记录、`verify.sh 0` 通过。冷启动顺序日志为 `F368_XRAY_READY` → `F368_SMARTDNS_READY` → dnsmasq 重启；逐秒 DNS 窗口 165 样本中 2 次单秒失败、最长连续失败 1 秒。`/tmp/etc/fss_hosts` 27 行，`timeout-zig` 返回 0/124，`isutf8` 保留。
- 业务核对：20 个有效节点未变，6053 的 `airdns` PID 跨升级保持 2984，节点域名经 6053 与 53 查询均成功；录像 5 项、Google AI、Docker 规则摘要与规则顺序校验通过；升级后可用内存约 110 MiB，服务 RSS 正常（xray 约 30 MiB、AnyTLS 约 6 MiB、SmartDNS 约 25 MiB）。
- 热重载试验：`trial.sh save/arm/enable` 输出 `hot_checkpoint_verified`、`trial_armed`、`seeded`；按 11→5→3→11→11→clear 切换，外出 IP 摘要分别为独立值并在切回 11 后复原，退出后三份 DNS 摘要全部 OK；`reapply` 复用 PID，`cold` 完整重建为新 PID 且 `verify.sh 1` 通过；`trial.sh commit` 输出 `commit ok`，`guard.sh status=committed`、`trial.sh status=committed`、无残留开机钩子，最终 `hot=1`。
- 观察期发现的仅是验证机侧问题：macOS 系统解析器（优先 IPv6 DNS）对 Google/YouTube 返回错误地址导致 `/health` 503；路由器 IPv4/IPv6 直查均返回正确 Google 地址，改为探测脚本直查路由器 53 并固定解析后恢复健康，非路由器故障。
- 升级后现场空间：`/jffs` 可用 22,144 KiB，`/data` 可用 3,736 KiB。
- 30 分钟观察（最后一次生产变更后）：路由器样本 180 条、跨度 1,854 秒，最低可用内存 98,788 KiB，xray/anytls-zig/smartdns/airdns 进程身份均未变；RSS 峰值分别为 31,736 / 7,780 / 25,192 / 6,420 KiB（AnyTLS 仍呈缓慢增长，需持续关注）。LAN 探测 123 条（最大间隔 15 秒）：百度 123/123、YouTube 123/123、Cloudflare 123/123、Google 122/123（一次孤立失败），QQ 返回 501 属预期。DNS 122 轮：5 个有 A 记录目标均 rcode 0 且有应答，files.1drv.com 无 A 记录属预期。最终 `verify.sh 1` 通过。

## 收尾与保留

- 已完成收尾：停止路由器 `sample.sh` 与本机采样/DNS 观测/加密传输，移除 `/tmp/f368` 临时目录与本地临时监听；保留 `/jffs/f368` 加密恢复点（含 `hot/` 试验快照）、本机 LAN 备份 `baseline.enc` 以及持久校验脚本。
- 未启用 `强制安全` 与 `节点域名仅解析 IPv4`；`isutf8` 保留在 `/koolshare/bin/isutf8`。
