# 上游升级与补丁重建

当前版本锁定在 3.6.8，包型为 ARMv7 HND Full。以下步骤适用于 3.6.8 同步准备及 3.6.6 定制版升级。升级工具脚本已重定向到 `/jffs/f368`、`/tmp/f368` 和 `/tmp/f368-private`。已完成的生产机不可重复切换；后续版本先复制新的版本锁和恢复目录，重新评估安装清单与配置字段。生产机不要直接点击在线更新，否则官方脚本会覆盖定制。

## 准备与验证

在仓库根目录使用 Python 3.12 以上、jq 和标准 Unix 工具。下载只用于获取构建输入。3.6.8 包缓存在 `.cache/368`，旧 3.6.6 现场记录见 [3.6.6 升级记录](upgrade-3.6.6.md)。

```sh
mkdir -p .cache/368
rev=$(jq -r .revision upstream.lock.json)
curl -fLsS "https://raw.githubusercontent.com/hq450/fancyss/$rev/packages/fancyss_hnd_full.tar.gz" -o .cache/368/fancyss_hnd_full.tar.gz
python3 scripts/upgrade/payload.py
python3 scripts/upgrade/prepare.py
python3 -m unittest discover -s tests -v
```

构建先检查 SHA-256、归档成员及原始文件清单，再在独立目录重建补丁和大小记录。生成的 `.cache/368/targets`（119 行）用于快照，`.cache/368/bundle` 是私有待验证目录。校验 `tools.sha256`、`payload.sha256` 和 `live.sha256`。由升级脚本抽取本次上游包的空间规划和原子替换函数，禁止执行原安装入口。预检只适用于当前十个二进制已在 /data 的布局，拒绝计划外删除、路径变更和空间不足。

## 3.6.6→3.6.8 升级顺序（准备）

1. 读取公开验收说明和 [3.6.8 同步准备与验收](upgrade-3.6.8.md)。保持生产在 3.6.6 时，通过 LAN SSH 核对来源：`SSH_CONNECTION` 的客户端地址应经 `br0` 路由，并在 `/proc/net/arp` 的 `br0` 项中存在 MAC。仅把该管理客户端网卡小写冒号格式 MAC 加换行的 SHA-256 留在路由器本地。
2. 在工作站构建 `.cache/368/bundle` 并完成本地测试。按旧流程准备 LAN 备份机上的 `scripts/verify`、`scripts/backup/vault.py` 与 `scripts/upgrade`，采集基线并开启一次性加密备份服务。路由器新建独立的 `/jffs/f368` 与 `/tmp/f368`，保留原 `/jffs/f366` 恢复点不动。
3. 将 `.cache/368/targets`、升级脚本、`ws.sh`、`identity.sh` 与 `url` 放入 `/jffs/f368`，在持久目录执行 `/bin/sh acl.sh pin "$MAC_DIGEST"` 和 `/bin/sh identity.sh >identity`，检查摘要非空。`acl.sh` 不再依赖 ACL 设备行；允许设备列表为空。临时目录启动 `sample.sh`，记录至少十分钟切换前样本并另标备份、隔离测试和测速时段。
4. 确认可用内存和磁盘空间（演练至少 100 MiB）。在 `/jffs/f368` 依序执行 `/bin/sh snapshot.sh capture`、`/bin/sh snapshot.sh drill`、`/bin/sh guard.sh drill`，核对输出 `restore_verified` 与 `timeout_drill_ok`。3.6.8 新增 `bin/dns_cache_mgr`、`bin/timeout-zig`、`scripts/ss_chinadns_cache.sh`，均位于 JFFS；预计 `/jffs` 净增约 150 KiB、`/data` 约 27 KiB，以现场测量为准。`isutf8` 由官方安装脚本保留但不再列入清单。
5. 将已校验 bundle 内容放入 `/tmp/f368/shadowsocks` 及工具文件。执行 `/bin/sh install.sh preflight` 两次，比较 `plan_actions.tsv`；应显示约 112 项安装记录（无熵设备跳过 haveged）、10 个 offload 二进制仍在 `/data`、无计划外删除。核对新增文件与剩余空间。用新 `sub-tool`、`node-tool`、`timeout-zig` 核对可执行，在隔离目录检查 6053 独立解析、三个出站、AnyTLS 端点与 SmartDNS 配置。
6. 核实版本、身份、配置、DNS、磁盘、内存、LAN 探测和第二条管理会话。在 `/jffs/f368` 执行 `/bin/sh guard.sh arm`，在另一条 SSH 会话进入 `/tmp/f368`，使用 `nohup /bin/sh apply.sh >apply.log 2>&1 </dev/null &` 执行一次。通过 `phase`、守护及核心状态判断完成情况；提前退出时先查受限日志，禁止盲目重跑。
7. 在启动日志核对 Xray 先于 SmartDNS 就绪（`F368_XRAY_READY`、`F368_SMARTDNS_READY`），并检查 `verify.sh 0`、`/tmp/etc/fss_hosts`、空 ACL 默认策略、VoWiFi 规则位置与录像规则顺序。通过新管理会话核对三轮 LAN 样本后按需 `/bin/sh /jffs/f368/guard.sh renew`，核对安装记录与进程身份。使用 `bench.sh` 的 small、cancel、one、two 入口分开测速。
8. 在 `/jffs/f368` 用 `trial.sh` 的 save、arm、enable 分别保存配置快照、启动配置守护、启用热重载。按旧流程只使用临时测试域名执行 11→5→3→11→11→clear 切换，每步核对实际出口、Xray API、AnyTLS 和 DNS；试验失败按[恢复指南](rollback.md)处理。
9. 保存 DNS 设置或使用 SmartDNS 快速应用后，逐秒核对 LAN DNS 无长时间等待，确认 `reload_dns_runtime` / `reload_smartdns_cache` 的 dnsmasq 重启与 53 监听核验生效。核对 `timeout-zig`、`dns_cache_mgr` 可执行和订阅隔离同步结果后，再决定是否提交长期变更。最后观察至少 30 分钟，清理临时文件并保留加密恢复点。

## 3.6.4→3.6.6 操作记录（历史）

以下操作记录保留当时 LAN 管理和临时设备排除的现场假设，仅供回溯；其中路径和版本针对 3.6.6 升级，不能直接用于 3.6.8。后续升级按当时实际管理路径和用户选择的 ACL 做比较，允许设备列表为空。不要将旧设备身份核对插入运行脚本。

1. 读取公开验收说明。通过 LAN SSH 交叉核对网卡 MAC、网关 ARP 和官方 ACL 模式 0。仅在路由器本地保存摘要。工作站只做 SSH 和代码处理。新建的私有目录权限 0700，临时配置、日志和密文 0600。
2. 在 LAN 树莓派专属目录保留 `scripts/verify`、`scripts/backup/vault.py` 与 `scripts/upgrade` 的相对路径。用 `/bin/sh scripts/upgrade/probe.sh "$ROUTER_LAN_IP"` 采集基线，再用 `python3 scripts/backup/vault.py "$PI_LAN_IP" "$ROUTER_LAN_IP" --seconds 10800` 开启一次性加密备份服务。长时间观察前确认各采样进程仍在运行。
3. 在路由器新建 /jffs/f366 和 /tmp/f366。将 acl、guard、identity、snapshot、ws、trial 脚本与 targets 放在持久目录。url 文件指向局域网备份机 18664 端口的 /baseline.enc。在持久目录执行 `/bin/sh acl.sh pin "$MAC_DIGEST"`。摘要取本机网卡小写冒号格式 MAC 加一个换行的 SHA-256。执行 `/bin/sh identity.sh >identity`，检查摘要非空。临时目录启动 sample.sh，输出写入 samples。记录至少十分钟的切换前样本，并另行标记备份、隔离测试和测速时段。
4. 确认可用内存高于快照预算并至少有 100 MiB。在持久目录依序执行 `/bin/sh snapshot.sh capture`、`/bin/sh snapshot.sh drill`、`/bin/sh guard.sh drill`。检查独立下载、解密、权限、文件、链接和 ACL。核对超时演练完成，无其他守护运行。
5. 将已校验 bundle 的内容放入临时目录。执行 `/bin/sh install.sh preflight` 两次，比较生成的 plan_actions.tsv。核对写入目标与剩余空间。使用新 node-tool 在私有目录生成三个出站的候选运行产物，核对除监听端口外的字段。用 isolate.sh 运行回环实验，由 LAN 树莓派发起候选测试，完成后让隔离实例退出。
6. 再次核实版本、身份、配置、DNS、磁盘、内存、LAN 探测和第二条管理会话。在持久目录 `/bin/sh guard.sh arm`，在另一条 SSH 会话进入临时目录，使用 `nohup /bin/sh apply.sh >apply.log 2>&1 </dev/null &` 执行一次。通过 phase、守护及核心状态判断是否完成。进程提前退出时先查受限日志，禁止盲目重跑。
7. 通过新的管理会话验证三轮 LAN 样本后按需 `/bin/sh /jffs/f366/guard.sh renew`。核对 110 项安装记录、进程、业务规则、ACL 和 LAN。使用 bench.sh 的 small、cancel、one、two 入口分开测速。关热重载执行一次完整插件重启，从 .200 逐秒检查 DNS，执行 `/bin/sh verify.sh 0`。至少观察 10 分钟后才能 commit。
8. 在 /jffs/f366 用 trial.sh 的 save、arm、enable 分别保存和验证加密配置、启动配置守护、启用热重载。只用 test 11、test 5、test 3、test 11、test 11、test clear 切换临时域名。每步同步检查 .200 实际出口、Xray API、AnyTLS 和 DNS。reapply 验证复用，cold 验证完整重建。仅在已移除测试规则、配置摘要和最新 LAN 探测匹配时 renew 或 commit。试验失败按[恢复指南](rollback.md)处理。
9. 最后一次生产变更后重新观察至少 30 分钟。使用 report.py 和 usage.awk 汇总，核对 .250 的自然上传和队列，确认两个守护均无 pending、临时开机入口已撤。关闭临时传输与采样，清除本次生成的私有暂存文件，保留加密恢复点和必要校验器。

## 历史流程，仅供回溯

以下记录对应旧分支 a9426d8。其构建器现在从 `scripts/migration/upstream-364.lock.json` 读取固定基线。不得在当前生产环境运行旧版切换和回退入口。

此前锁定 3.6.4 的 `hnd_full`。原始压缩包按提交和 SHA-256 校验，补丁按文件字节和唯一上下文核对。上游安装器、编译好的客户端与规则均来自该压缩包。独立维护分支不存储安装包。

## 本地重建

需要 Python 3.12 以上、jq、Shell 和常用 Unix 工具。在仓库根目录运行下列命令。下载只用于取得构建输入。

```sh
mkdir -p .cache/364
curl -fLsS https://raw.githubusercontent.com/hq450/fancyss/c6e950dfdfc47dc3b0c4b0388f75ac209eca3b39/packages/fancyss_hnd_full.tar.gz -o .cache/364/fancyss_hnd_full.tar.gz
python3 scripts/migration/prepare.py
python3 scripts/backup/manifest.py .cache/364/official/shadowsocks > .cache/364/targets
python3 -m unittest discover -s tests -p 'test_*.py'
```

`before.sha256` 核对官方输入，`after.sha256` 核对暂存补丁，`live.sha256` 核对生产脚本。三个文件与 `overlay/` 均生成在本地缓存。校验不通过时先检查版本、快照和上下文，不要强行套用。

## 维护范围

- Wi-Fi Calling 的主链规则放在忽略集合之后、ACL 之前。完整启动和 NAT 重建使用同一调用点，局部 ACL 重载使用等价的 iptables-restore 行。
- 独立 DNS 在停旧服务之前预检目标节点。运行身份取自实际 Xray 配置。若将来要移除 6053，需先独立验证官方专属 DNS 的冷启动、切换、订阅和故障恢复。
- 录像分流继续使用现有 DIRECT 自定义预设，保留可信 DNS。不得使用宽泛的 Microsoft 直连覆盖 Graph 和登录域名。对显式顶级域名后缀保留兼容，裸单词仍拒绝。
- 一次性迁移入口跳过无关固件清理、全目录二进制权限改写和已验证的 raw 密码猜测性转换。旧版由守护包装脚本停止，新版校验后单独启动。
- 3.6.7+ 的同方案 DNS 热重载（`reload_dns_runtime`）和 SmartDNS 缓存快速应用（`reload_smartdns_cache`）在 SmartDNS 7913 重启后，使用与热重载相同的 dnsmasq 重启及 53 监听核验；其他情况保留上游 HUP 行为。

## 下一个版本

官方在线更新能力已恢复，整包覆盖可能清掉补丁。升级前核对发布提交、版本清单、包型和安装脚本，检查是否已由官方解决当前差异。用独立缓存生成候选文件，重新计算备份范围和空间要求，复跑测试。对比 6053 解析、三个出站、订阅引用、录像流量、UDP 及主 LAN 例外。通过后更换锁定信息。

本次脚本固定了旧版 3.5.30、包型、家庭专属规则和管理路径。后续升级需基于当时的安装状态创建新的独立恢复点，不能复用本次守护目录或直接再跑本次切换脚本。禁止将密文、密钥、生产 dbus、订阅、完整日志或真实节点配置提交至 Git。

## 本次脚本协作顺序

以下仅说明本次从旧版迁移的前置条件和顺序。目录非空、设备版本不匹配、管理路径改变或回滚校验失败时，先排查并保留旧服务。所有设备上的临时目录用 0700，日志和快照用 0600。

1. 树莓派建立独立工作目录，放置 `scripts/backup/vault.py`、`scripts/verify/`。从该目录运行 `python3 scripts/backup/vault.py PI_LAN_IP ROUTER_LAN_IP`。通过 `python3 scripts/verify/lan.py ROUTER_LAN_IP --count 3` 记录基线，另运行 `--udp`。不要使用工作站公网结果。
2. 路由器创建新的 `/jffs/f364` 和 `/tmp/f364`。前者存放 targets、snapshot.sh、guard.sh、identity.sh，url 文件仅一行 `http://PI_LAN_IP:18664/baseline.enc`。后者存放补丁目录、三份校验清单、apply.sh 和采样工具。在持久目录执行 `sh identity.sh >identity`、`sh snapshot.sh capture`、`sh snapshot.sh drill`、`sh guard.sh drill`。取回校验须全部通过。
3. 在临时目录从旧进程活动标记提取纯数字节点 ID 写入 ids。用候选 node-tool 创建临时分流产物，检查密码、服务器、SNI、证书策略与现网相同。仅在回环端口启动隔离客户端。用临时 SSH 转发让树莓派测试每个出站，测试后关闭临时进程。不输出配置或口令。
4. 在路由器重新校验官方包摘要，确认 `/tmp/shadowsocks` 此前不存在，解包后运行 `sh preflight.sh`。脚本检查候选文件、域名集合和空间，不触发安装。不可在生产直接运行临时的 migrate.sh。
5. 在树莓派用 `python3 scripts/verify/lan.py ROUTER_LAN_IP --count 225 --interval 15 >during.jsonl` 持续采样。路由器执行 `sh /jffs/f364/guard.sh arm`，保持原 SSH 连接，另开连接核对管理路由及守护状态，启动 sample.sh。将 apply.sh 用 nohup 脱离 SSH 运行，输出定向到私有目录。轮询 phase、守护、LAN 和录像队列。失败或到期时先检查回滚状态，不能并发安装。
6. `router.sh` 核验进程、规则和定时任务。树莓派的 dns.py 直查路由器，lan.py 验证 HTTPS 和 UDP。执行两轮插件内置批测、停止清理、一次插件重启及隔离切换。运行 `python3 scripts/verify/accept.py` 检查最近三次 LAN 样本。守护续期与确认必须经新建 SSH 会话，前 10 分钟内不得确认。保留重启后完整 30 分钟观察窗口，使用 watch.py 和 usage.awk 汇总。
7. 结束时撤除临时钩子、停止采样和密文传输，清理路由器私有暂存目录。保留独立恢复点。参见 [回退指南](rollback.md)。

### 启动顺序

构建工具现在直接包含 `patches/airport-dns/sequence.sh`。单文件修复工具 dns-fix.sh 仅用于本次首轮 3.6.4 脚本升级至修正版，固定检查前后文件摘要，不用于常规安装。dns_startup.sh 和 dns_pair.py 在隔离环境用两个回环解析器对照启动顺序，dns_window.py 在 LAN 测试机按秒直接询问家庭网关。探测结果应分别记录 DNS 可用性与 HTTPS 可用性。
