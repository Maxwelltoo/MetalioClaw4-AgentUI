# 从外部项目看设备能力与通信

设计笔记，尚未实现生产协议。资料来自两个固定版本的静态阅读，未在 Metalio 上运行这两个项目。

## 可借鉴的行为

| 项目 | 源码和文档中的行为 | 对本项目的启发 |
|---|---|---|
| Muse Gadget SDK | [注册与设备指南](https://github.com/facebookincubator/muse-gadget-sdk/blob/6a1630e38ee1444b648beea70b02a2ef10bc9ac1/protocols/DEVICE.md#L78-L128)区分简短注册和按需查询的详细说明。[ESP32 实现](https://github.com/facebookincubator/muse-gadget-sdk/blob/6a1630e38ee1444b648beea70b02a2ef10bc9ac1/esp32/main/noise_control.cpp#L2149-L2168)在连接后发起注册。 | 设备主动连出。注册时发送版本、能力摘要和修订号。单位、参数范围、动作和示例按需读取。指南只提供信息，不授予权限。 |
| Muse Gadget SDK | [调用分发](https://github.com/facebookincubator/muse-gadget-sdk/blob/6a1630e38ee1444b648beea70b02a2ef10bc9ac1/esp32/main/noise_control.cpp#L2838-L2860)及[重连退避](https://github.com/facebookincubator/muse-gadget-sdk/blob/6a1630e38ee1444b648beea70b02a2ef10bc9ac1/esp32/main/noise_control.cpp#L3017-L3048) | 唤醒、换网后重新注册。只分发已注册动作。对高代价操作检查剩余电量、资源占用和用户许可。无需照搬其服务端依赖或多层加密栈。 |
| PhoneBox | [应用目录](https://github.com/ersinkoc/phonebox/blob/4ee8fc42de399ddbdfbed337aac831fa31c76372/agent/PhoneBox.Agent/Program.cs#L1901-L1915)区分 `supported`、`canOpen` 并以 ID 操作。[状态流](https://github.com/ersinkoc/phonebox/blob/4ee8fc42de399ddbdfbed337aac831fa31c76372/agent/PhoneBox.Agent/Program.cs#L1378-L1437)提供快照、推送和授权复核。 | 区分设备能做什么、此刻能否执行、调用方能否执行。状态恢复优先拿快照。设备或应用被撤销授权后终止相关流。 |
| PhoneBox | [Android 配对](https://github.com/ersinkoc/phonebox/blob/4ee8fc42de399ddbdfbed337aac831fa31c76372/android/app/src/main/java/net/oxog/phonebox/deskpanel/AgentLink.kt#L26-L36)及[流恢复](https://github.com/ersinkoc/phonebox/blob/4ee8fc42de399ddbdfbed337aac831fa31c76372/android/app/src/main/java/net/oxog/phonebox/deskpanel/AgentStream.kt#L6-L38) | 用本地配对确认设备身份。区别可重放事件、可刷新状态与不可盲重试的动作。面板状态流不保证逐事件回放。 |

## 建议先验证的最小契约

1. 设备和 NAS 都能主动连接自有中继。局域网可直连。优先实测单条 WSS 控制连接，比较 HTTPS 快照加 SSE 在待机、TLS 内部堆和重连流量上的代价，再定传输。音频、照片和应用包按需走有界分块传输，避免占住控制队列。
2. 能力以稳定 ID 和主版本标识。静态描述、动态可用性、调用者授权分别建模。以 TF 卡为例，`storage` 受支持，卡拔出后 `available=false`，插卡后仍需按应用目录和权限判断写入。未报告的字段保持未知。实体 SIM 取出不会令设备永久失去蜂窝能力。
3. 每次建立会话后校验身份、交换能力修订号、同步快照，再接收带序号的增量。旧会话事件丢弃，序号断档时再取快照。状态可合并，动作结果按请求 ID 单独查询。命令包含有效期和去重 ID。结果不明时，先查再决定是否重试。重启后也要防止再次拍照或开始录音。
4. NAS 校验调用方和动作范围，板端在执行时重新检查权限和资源。相机、麦克风等敏感动作必须支持本地指示、停止、超时和撤权。区分用户确认、设备忙、无介质、未授权和不支持。网络和驱动均不得阻塞 LVGL 线程。
5. 现有 USB 配对与局域网部署工具只服务开发。不要直接把开发端口暴露到公网。生产协议与应用发布权限分开，板端脚本仅能使用授予的能力。

无需新增应用即可用四个故障案例验证这些语义。运行中移除 TF 卡，断网后丢失动作回执，录音时撤销许可，设备睡眠期间积累过期命令。以上均为后续测试计划。
