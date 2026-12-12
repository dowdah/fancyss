# 上游升级与补丁重建

当前锁定 3.6.4 的 `hnd_full`。原始压缩包按提交和 SHA-256 校验，补丁按文件字节和唯一上下文核对。上游安装器、编译好的客户端与规则均来自该压缩包。独立维护分支不存储安装包。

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
