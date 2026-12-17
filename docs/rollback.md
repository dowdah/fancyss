# fancyss 家庭路由器恢复

3.6.8 已于 2026-12-17 部署。当前升级前恢复点为 `/jffs/f368`（回到 3.6.6，快照保存了部署前配置与含热重载开启的 DBus；不要复用 `/jffs/f366` 的密钥、目录或守护脚本）。以下 3.6.6/3.6.4 内容仅作历史回溯。

## 3.6.8 回退到 3.6.6

恢复到部署前快照会覆盖 3.6.8 期间新增的节点、订阅、ACL 和设置；先保存需要保留的变更。恢复点密钥只保存在路由器 `/jffs/f368`，密文由 LAN 备份机保存；URL 指向本机回环 `127.0.0.1:18664/baseline.enc`，部署时通过 SSH 反向隧道提供。不要在公网暴露 vault 或密钥。

1. 在 LAN 备份机的部署工作目录恢复只读 vault，并保持 SSH 反向隧道（端口与路由器 `/jffs/f368/url` 一致）：

```sh
python3 scripts/backup/vault.py 127.0.0.1 127.0.0.1 --read-only --seconds 7200
ssh -N -R 127.0.0.1:18664:127.0.0.1:18664 -p 2333 ROUTER_USER@ROUTER_HOST
```

2. 在路由器确认无进行中的升级/试验，并做隔离校验：

```sh
cd /jffs/f368
/bin/sh guard.sh status
/bin/sh trial.sh status
/bin/sh snapshot.sh drill
df -k /jffs /data /tmp
grep MemAvailable /proc/meminfo
```

3. 仅在演练输出 `restore_verified` 且明确要覆盖当前配置时，脱离 SSH 执行回退；不要改写 `pending` 或并发重试：

```sh
umask 077
nohup /bin/sh guard.sh rollback </dev/null >manual.log 2>&1 &
```

4. 用新 SSH 会话确认 `/bin/sh /jffs/f368/guard.sh status` 返回 `restored`，核对版本 3.6.6、Xray、AnyTLS Zig、SmartDNS、6053、定时任务、ACL 与 LAN。若失败先保留受限日志，检查密文摘要、隧道、空间与挂载点，确认后再重试。

## 3.6.6 → 3.6.4 恢复顺序（历史）

局部异常先处理对应功能。热重载专项失败时优先恢复 3.6.6 的试验前配置。需要恢复整个插件时才使用本次 3.6.4 快照。下文另附 3.5.30 的历史流程，不能混用两个版本的密钥、目录和脚本。

### 只取消热重载

先确认没有在途试验或更新，在 fancyss 页面关闭 Xray 热重载并完整应用。保留所有正式分流。检查当前管理连接、用户设置的 ACL、三个出口和 SmartDNS。切勿在未清除临时测试规则时直接确认试验。

本次试验有独立的设备本地恢复点，位于 `/jffs/f366/hot/settings.enc`。密钥留在路由器上。试验守护活动时可以使用以下命令查询、恢复。恢复会覆盖试验开始后修改的分流字段。已确认或已恢复的试验不能再次调用此入口。

```sh
cd /jffs/f366
/bin/sh trial.sh status
# 仅在上面显示 pending 且没有试切正在执行时恢复
umask 077
nohup /bin/sh trial.sh restore </dev/null >trial-recovery.log 2>&1 &
```

### 整包回到本次升级前的 3.6.4

仅适用于原设备。该操作会覆盖之后新增的节点、订阅、ACL 和规则。先保存需要保留的后续变更，核对当前管理路径，排除尚在运行的配置试验及其他安装进程。切换前要重新检查磁盘、内存和恢复点。在路由器端使用明确的 `/bin/sh`，固件的 `/usr/sbin/sh` 指向另一程序。

1. 在 LAN 验收机进入 `~/fancyss-366`，检查密文和上次停止标志，临时提供只读下载。用实际家庭 LAN 地址代入两个变量。不要绑定到公网接口。

```sh
cd ~/fancyss-366
test -s baseline.enc || exit 1
if test -f stop; then mv stop "stop.$(date +%s)"; fi
python3 scripts/backup/vault.py "$PI_LAN_IP" "$ROUTER_LAN_IP" --read-only
```

2. 在路由器查询两个守护状态，确认无冲突。查看 `/jffs`、`/data`、临时空间及 MemAvailable。演练需要至少 100 MiB 可用内存。在正式恢复前等待较空闲的时段，核对来源、启动入口和隔离校验。

```sh
cd /jffs/f366
/bin/sh guard.sh status
/bin/sh trial.sh status
df -k /jffs /data /tmp
grep MemAvailable /proc/meminfo
/bin/sh snapshot.sh drill
```

3. 仅在明确要覆盖生产且看到 `restore_verified` 后，在同目录脱离 SSH 执行。不要改写 `pending` 或并发重试。

```sh
umask 077
nohup /bin/sh guard.sh rollback </dev/null >manual.log 2>&1 &
```

4. 使用新 SSH 会话确认 `/bin/sh /jffs/f366/guard.sh status` 返回 `restored`，确认 3.6.4、Xray、AnyTLS Zig、SmartDNS、6053、定时任务、ACL 和家庭 LAN。核对 3.6.4 旧版规则可能具有的录像域名重叠问题。关闭树莓派临时下载服务。若恢复失败，保留本地受限日志，先检查密文摘要、路由、空间及挂载点。

原升级守护的管理来源核验仅对应当时的 LAN 调试环境。后续已删除临时设备排除，当前插件运行不读取该设备摘要。回退到 3.6.4 会恢复快照当时的 ACL，恢复后应在页面按现行需求调整。保留恢复目录用于密文解密和应急恢复。

---
# 回退至 3.5.30 独立维护版

恢复点对应切换前的整套插件。恢复会覆盖升级后新增或修改的节点、订阅、策略、缓存及插件设置。需要保留后续变更时先另作备份。不要用此快照恢复其他设备。

## 恢复点和使用条件

树莓派的 `~/fancyss-364/baseline.enc` 是密文。路由器 `/jffs/f364/` 的权限为 0700，包含本机密钥、密文摘要、脚本及守护状态。保护整个目录，密钥丢失就无法解密。备份没有外部密钥副本，不能替代整机灾难恢复。不要把密钥放在树莓派或仓库中。

传输服务仅绑定家庭 LAN 的指定地址并检查客户端来源。使用本机保存的 SHA-256 在解密前核对密文，AES-256-CBC 使用独立随机口令和 PBKDF2。首次上传之后禁用覆盖。恢复依赖局域网、树莓派和路由器本地工具，不依赖外网。服务 7200 秒后自动退出，迁移完成时提前关闭。

## 手动恢复

1. 在备份树莓派进入私有目录。以下参数在执行前替换为家庭 LAN 地址，保持监听仅限 LAN。

```sh
cd ~/fancyss-364
test -s baseline.enc
if test -f stop; then mv stop stop.previous; fi
python3 scripts/backup/vault.py PI_LAN_IP ROUTER_LAN_IP --read-only
```

2. 在路由器上查看状态，先执行隔离恢复校验，必须看到 `restore_verified`。演练将临时占用约 60 MiB RAM。安排空闲时段并预留足够内存。

```sh
cd /jffs/f364
/bin/sh guard.sh status
/bin/sh snapshot.sh drill
```

3. 确定要回退后，在路由器独立于 SSH 运行以下命令。不要在正常验收时运行。

```sh
cd /jffs/f364
umask 077
nohup /bin/sh guard.sh rollback >manual.log 2>&1 </dev/null &
```

4. 等待 `guard.sh status` 返回 `restored`，再复核版本、Xray、旧 Go helper、6053、SmartDNS、节点和 LAN。恢复日志在路由器本地，禁止公开。恢复失败时保留恢复点，先查 LAN 通路、空间与进程状态。关闭树莓派的只读服务。

## 自动保护

正式切换前运行 `guard.sh drill`，在隔离目录制造到期，走独立下载、解密、解包、文件和软链接校验路径，重复触发不会改写生产。该测试没有在生产执行覆盖式回退。`arm` 启用 600 秒单调时钟倒计时。看护进程使用互斥锁，检测到重启、失败标志或期限届满时尝试恢复，最多三次。先检查家庭 LAN 样本，再从新的 WireGuard SSH 会话执行 `renew` 或 `commit`。确认会删除临时开机钩子。确认之后由手动恢复流程接管。
