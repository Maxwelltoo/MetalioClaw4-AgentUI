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

需要确认的动作分为 prepare 和 confirm。prepare 请求示例为 `{"phase":"prepare","args":{"entity":"light.kitchen"}}`。它返回一次性 nonce、摘要和不超过 30 秒的有效期。confirm 请求携带同一个 nonce 和设备生成的 client token，NAS 只接受一次。nonce 在消费或 30 秒后失效。当前进程保留 client token 60 秒，断线和应用退出不会主动撤销 nonce。

## 当前授权边界和 Package v2

Package v2 在现有 104 字节头之后携带 action 清单。catalog 解析后，宿主把清单放入 `terminal_host_t.actions`，运行时只允许清单中的 action。设备发往 NAS 的 op10 请求由宿主注入当前安装包的 app id，NAS 用这个 id 绑定 prepare/confirm 会话。首版限定 `io.metalio.<slug>` 只能使用 `action.<slug>`。op10 载荷为单字节长度、1 至 31 字节 slug 和最多 96 字节 JSON。NAS 拒绝 JSON 中的 `uid` 和 `name`。确认示例为 `{"phase":"confirm","nonce":"由准备响应提供","client_token":"唯一请求标识"}`。该协议依赖可信安装器和已配对设备，不能证明包签名或用户已点击确认。

当前旧包没有 action 清单，旧版宿主也没有应用身份，因此所有未验证 action 默认返回 `denied`。旧包仍可被新固件安装，Package v2 需要支持它的固件版本。旧固件会拒绝 v2 body，避免把元数据误当脚本或资源。

## Home Assistant 灯光适配器

默认不注册控制动作。管理员通过服务环境提供 `METALIO_HA_URL`（HTTPS 源或本机回环 HTTP）、`METALIO_HA_LIGHTS`（逗号分隔的 light 实体白名单）和 `METALIO_HA_TOKEN`（由服务端私密配置提供）。启动后从子进程环境移除该令牌。设备不能指定地址、服务名、路径或凭据。

`io.metalio.smart-home` 声明 `action.smart-home` 后可发送 `{"phase":"prepare","args":{"entity":"light.demo","on":true}}`。应用展示返回的 summary，用户确认后才发送 confirm。仅支持显式开或关，禁止 toggle。返回 accepted 只表示服务接受请求，须重新读取实体快照核对状态。

所有动作强制两阶段确认。参数只允许扁平对象，最多 8 个字段，值为布尔、32 位整数或可打印字符串。注册表最多保留 64 个待确认动作和 256 个短期令牌，同一时间只执行一个处理器。超时不会取消已发出的请求，执行槽在处理器退出后释放。遇到 timeout 或 unavailable 应先读取状态，不要自动重试。进程重启会使全部待确认动作失效。模拟服务回归可在 daemon 目录运行 `python3 -B -m unittest test_home_actions`。
