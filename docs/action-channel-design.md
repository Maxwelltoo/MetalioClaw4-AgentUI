# 应用动作通道设计

当前应用只有只读 `data.<slug>`。控制能力单独使用 `action.<slug>`，不能把动作参数伪装成采集器输入，也不能把 Home Assistant token、URL 或命令传到设备。

## 第一版边界

- Lua 使用 `t.request('action.<slug>', compact_json, callback)`，参数 JSON 是紧凑 UTF-8 文本，首版最多 96 字节，整个请求消息不超过现有 128 字节消息区。
- 新动作使用独立远端操作号 10，不复用 `data` 或 Inbox 操作。
- 动作必须在已安装应用的 manifest 中声明，并通过固定的 NAS handler 白名单映射。
- NAS 重新校验 action 名称、参数 schema、目标实体和权限。禁止 shell、任意路径和任意 Home Assistant service 名称。
- 每个动作声明超时、确认级别和幂等要求。设备只显示短摘要，不接触凭据。
- 第一版响应是受限 JSON object，设备沿用结构化 table 回调。

## 确认与重放

需要确认的动作分为 prepare 和 confirm。prepare 请求示例为 `{"phase":"prepare","name":"action.smart-home","args":{"entity":"light.kitchen"},"uid":"inbox"}`。它返回一次性 nonce、摘要和不超过 30 秒的有效期。confirm 请求携带同一个 nonce 和设备生成的 client token，NAS 只接受一次。超时、离线、应用退出都会使 nonce 失效。重复 client token 不得再次执行。

## 当前授权边界

当前应用包的 manifest 还只用于安装校验和元数据，未随脚本送入设备运行时。因此本阶段只完成了 action 名称格式校验、NAS 固定注册表和 op10 协议骨架，不能把 `action.` 前缀视为完整的 manifest 授权。正式开放控制前必须扩展包元数据或宿主启动参数，让运行时持有并校验已声明的 action capability。

第一版 Home Assistant 只允许固定的只读实体快照和少量明确服务，先验证协议、拒绝路径、超时和重放保护，再开放灯光或场景控制。
