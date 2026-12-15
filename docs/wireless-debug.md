# 脱线调试与 OTA 取舍

开发版启用一次 USB `python wireless.py enroll`。Windows 当前账号用 DPAPI 将配对材料保护在本地应用数据目录，板端保存在独立 NVS 命名空间，未额外启用 Flash 加密。持有调试凭据可控制界面和安装应用，仅在可信局域网使用，不将端口映射到公网。`python wireless.py forget` 需接 USB，撤销持久调试权限并移除本机缓存。该操作不影响 NAS 配对。此前旧版 USB 会话配对仍可暂时覆盖当前内存中的密钥，重启恢复持久身份。单设备环境，重新配对会替换旧身份。

在 terminal/tools 下运行 `python wireless.py status`、`python wireless.py logs`、`python wireless.py follow` 或 `python power.py -n 20 --interval 2`。普通 Client 在 Windows 优先使用已保存凭据。DHCP 改址后用 `python wireless.py address --ip <设备新地址>`，仅在认证成功后保存。建议在路由器保留地址。Wi-Fi 关闭或深度待机时无线服务不可达，唤醒后自动跟随工具会重连。

设备环形缓存保留 64 条事件，包括复位原因、调试命令名和结果、约 5 秒一次的电源快照。打印序号、启动后毫秒、事件、结果与可选读数，命令成功为 1，boot 携带 ESP reset reason。缓存不写盘，断电丢失，最早约为 5 分钟前，命令频繁时更短。出于隐私考虑不转发原始串口、日志参数、脚本文本及用户会话。无法恢复崩溃前最后一帧或离线引导日志，仍需 USB 排查早期启动故障。

`rx60` 是已有 Wxcho 任务最近一次状态。pending 为待采样，absent 为无应答，bus-error 为总线异常，ack 为有应答但配置未完成，configured 为驱动本次连接已成功写入限流设置。诊断读取不新增写操作。即使插 USB 也可为 configured。对照实验先拔 USB 保持相同亮度与页面约 30 秒，再置于已通电的 Qi 板上约 60 秒，必要时仅切断底座电源重复。留意电池净流 ma、端电压 mv 和 phase。无线输入可能只减缓放电，接收器应答本身不能证明充电。

## 整机 OTA 暂缓

[离线候选表](../partitions/v1/32m_ab_candidate.csv) 已通过 ESP-IDF 6.0.2 分区工具 32 MB、表偏移 0x9000 的二进制生成和回读。未用于板上构建，禁止直接套用现有刷写脚本。原 14 MiB factory + 15 MiB resources 改为两个 12 MiB OTA 槽和 5 MiB resources，otadata 从 0x1f96000 开始。NVS、PHY、唤醒模型、首个镜像及 factory_test 的起始偏移保持不变。现有 9,388,000 字节镜像每槽剩 3,194,912 字节。资源区移动且缩小，旧文件系统不会自动迁移。

正式切换前先核实资源实际占用和未来字体、语音模型增长空间。需私有备份、验证恢复路径、确认实际 bootloader 和回滚配置、验证新分区 MD5 和首次引导。必须单独实现固件认证、目标型号与布局校验、写非活动槽、断电恢复、试运行健康确认与自动回退，并以两版真实镜像和中断测试验收。目前只支持应用包无线更新。不要在运行中直接覆盖引导区、分区表或活动槽。
