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
