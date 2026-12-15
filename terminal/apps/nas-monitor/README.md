# NAS 状态 0.3.0

底部从左至右为返回 (76,654)、资源 (267,654)、任务 (551,654)。仅可计算百分比的有效数据绘制进度条，缺失和离线时折叠进度条，真实的 0% 保留轨道。

当前推荐通过 [Linux daemon](../../../daemon/README.md) 工作。首次安装服务并完成 USB 配对后，在设备上打开应用即可通过 Wi-Fi 自动采集。Lua 订阅 `nas.status`，离开应用后自动解除订阅。重新上电后配对仍有效，息屏时暂停请求。应用本身不收取 Agent 会话消息。仅在开发调试时使用下方旧通道，避免两个来源交替刷新同一份缓存。

## 0.1 桌面转发兼容模式

只读局域网开发版。设备端运行 Lua，桌面端通过已有 SSH 登录运行 Linux 采集脚本，经 USB 临时配对的 AES-GCM 开发连接推送数字。无需向 NAS 写文件、安装服务或开放额外端口。主机列表、密钥、目录内容、容器名和命令行不会下发到板。需要信任桌面端及已安装的开发脚本。

在仓库根目录，安装 `terminal/requirements.txt` 并连接已支持 `nas.status` 的设备。首次部署会替换当前 NVS 开发槽，默认示例仍在固件内。应用清单用于标明 ID 和版本，尚无自动安装管理器。

```sh
python terminal/tools/nas_feed.py user@host --deploy
# 保留当前脚本，恢复采集
python terminal/tools/nas_feed.py user@host
# 只发送一次
python terminal/tools/nas_feed.py user@host --once
```

每轮结束后等 15 秒。Ctrl+C 停止。采集器启动时需要 USB 和局域网，设备重启、IP 改变或其他工具重新配对后需重新启动采集器。命令运行在桌面前台，未添加开机启动。设备每秒只读本地缓存，样本到达后 45 秒过期，显示 `--`。更新年龄表示板端收到样本后的时间。桌面停止、SSH 失败与 Wi-Fi 中断都可能导致过期。

- CPU 为约 0.7 秒内非空闲、非 I/O 等待时间比例。内存按 `MemAvailable` 计算。磁盘按 `/vol1` 和 `/vol2` 实际挂载点计算已用占可用总量比例。未挂载显示 `--`。运行时间取 Linux uptime 整小时。
- 任务页显示 Docker 运行数、总数、unhealthy 数、当前非零退出数和 systemd 当前作业数。非零退出也可能是历史操作，不等同于当前故障。Docker 或 systemctl 不可用时对应指标为空。尚无 Agent 任务、容器控制或历史告警。
- 新开发操作码 7 的负载为版本字节 1 和十个网络序 uint16，顺序见 `nas_feed.py`，65535 表示缺失。仅覆盖 RAM 的最近一份快照。无有效采样时返回 `offline` 或 `stale`。
- 浏览器模拟可在 `terminal/simulator` 中运行 `node preview.mjs ../apps/nas-monitor/main.lua`，页面标明模拟数据。原生测试见 `terminal/tests/native.sh`。在仓库根运行 `c++ -std=c++17 -Iterminal/runtime test/nas_snapshot_test.cc -o /tmp/nas-test && /tmp/nas-test` 检查协议边界。
