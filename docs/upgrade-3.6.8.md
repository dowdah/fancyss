# fancyss 3.6.8 同步准备与验收

本文记录 3.6.6 定制版向官方 3.6.8 同步的准备状态。**尚未在现场部署**；现场安装、快照、验收和恢复点更新完成后应把实际结果补入本文，并同步更新 [rollback.md](rollback.md)。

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

## 尚未完成

- 路由器官网现场部署、独立加密恢复点创建、LAN/DNS/订阅/录像/UDP/测速观测及回滚演练；
- 现场结果与恢复点信息回填本文档及 `docs/rollback.md`。
