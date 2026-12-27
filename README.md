# fancyss 家庭网络兼容补丁

此分支以 [hq450/fancyss 3.6.8](https://github.com/hq450/fancyss/tree/f74fb3e28eda145f5f5efb8527e346d31dce5f7c) 的官方 `hnd_full` 包为基础，维护本地兼容补丁、迁移和验收工具。官方包、路由器配置和备份不入库。其他架构、Lite 包和其他版本尚未验收。3.6.8 同步与验收记录见[升级准备](docs/upgrade-3.6.8.md)，3.6.6 的现场记录保留在[3.6.6 升级记录](docs/upgrade-3.6.6.md)供回溯。

旧版 Go AnyTLS、跨平台打包和测试保留在本地标签 `archive/3.5.30-native-121ae5a` 及提交 `121ae5a`。保留的旧版[验收记录](doc/implementation/anytls-reliab1-post-deploy-brief.md)用于回溯，旧版并发策略不适用于官方 Zig 客户端。

## 使用

- [GCloud 独立分流、路由器自动选路和回退](integrations/gcloud/README.md)

- [3.6.8 同步准备与验收](docs/upgrade-3.6.8.md)
- [3.6.6 升级和验收（历史）](docs/upgrade-3.6.6.md)
- [历史迁移记录和验收](docs/migration-3.6.4.md)
- [备份和恢复](docs/rollback.md)
- [升级和补丁重建](docs/upstream-update.md)

### Wi-Fi Calling

默认使用上游 UDP 分流。启用直连会将主 LAN 发往外部 IPv4 单播目标的 UDP 500 和 4500 交给普通路由，同端口 IPsec VPN 也会受影响。若海外 SIM 在家中 Wi-Fi 下不能注册或通话，可在路由器 SSH 中运行以下命令，立即恢复原来的直连例外。

```sh
/koolshare/scripts/f364-vowifi set lan
/koolshare/scripts/f364-vowifi status
```

在手机上开启飞行模式，单独开启 Wi-Fi，检查运营商标志并试拨普通电话。计数增长只能证明规则命中。关闭直连使用 `/koolshare/scripts/f364-vowifi set off`。单设备模式示例为 `/koolshare/scripts/f364-vowifi set 02:00:00:00:00:01 198.51.100.0/24`，示例地址必须替换成实际值。配置保存在 `/jffs/configs/fancyss-vowifi-bypass.conf`，未配置时关闭。该补丁只对模式 7 的主 LAN 生效。

### 其他保留行为

- 独立 6053 服务继续使用现有受限配置。插件启动前检查目标节点，周期同步从活动 Xray 配置取得目标 ID。仅适用于已安装此服务的环境，详见 [引导解析说明](integrations/airport-node-dns/README.md)。
- 沿用自定义分流。只将专用的录像 DIRECT 预设纳入可信解析集合，保留显式顶级域名后缀。仅在录像 DIRECT 与内置代理规则同时存在时，将录像域名规则排到内置代理域名之前。录制端无需安装补丁。
- 设备直连按管理页面的 ACL 生效。允许删除最后一个设备条目，随后所有设备使用默认策略。日常启动、NAT 重建和局部应用均不依赖特定 MAC 或迁移目录。
- 更新前核对补丁兼容性。官方整包更新会覆盖运行脚本。

## 许可证

沿用 [GPL v3](LICENSE)。第三方程序使用各自许可证。
