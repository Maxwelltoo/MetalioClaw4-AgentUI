# 应用动作通道设计

当前应用只有只读 `data.<slug>`。控制能力单独使用 `action.<slug>`，不能把动作参数伪装成采集器输入，也不能把 Home Assistant token、URL 或命令传到设备。

## 第一版边界

- 新动作使用独立远端操作号，不复用 `data` 或 Inbox 操作。
- 参数是紧凑 UTF-8 JSON，首版最多 96 字节，避免超过现有 144 字节请求帧和 `Job` 的 128 字节消息区。
- 动作必须在已安装应用的 manifest 中声明，并通过固定的 NAS handler 白名单映射。
- NAS 重新校验 action 名称、参数 schema、目标实体和权限。禁止 shell、任意路径和任意 Home Assistant service 名称。
- 每个动作声明超时、确认级别和幂等要求。设备只显示短摘要，不接触凭据。

## 确认与重放

需要确认的动作分为 prepare 和 confirm。prepare 返回一次性 nonce、摘要和不超过 30 秒的有效期。confirm 必须携带同一个 nonce 和设备生成的 client token，NAS 只接受一次。超时、离线、应用退出都会使 nonce 失效。重复 client token 不得再次执行。

第一版 Home Assistant 只允许固定的只读实体快照和少量明确服务，先验证协议、拒绝路径、超时和重放保护，再开放灯光或场景控制。
