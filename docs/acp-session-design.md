# 持久 Agent 会话与数据卡片 · 设计提案

2026-12-14。现有 `session.send` / `session.recv` 是临时回环测试队列，不能作为会话历史或审批队列。以下保留最初设计，已完成的子集及限制见 [M4 操作与验收](m4.md)。原型开发与测试采用独立 Codex ACP，以下初始化记录早于该决定。NAS 上仅对 Hermes 做了 `initialize`，v1 返回 `loadSession`、`list`、`resume`、`fork` 和图片输入支持。未创建会话、读取历史或执行推理。

## 标准与边界

- NAS daemon 运行 [ACP v1 Client](https://agentclientprotocol.com/protocol/v1/overview)，按 `initialize` 的结果启用功能。先用 stdio 和官方 SDK，Agent 配置只保存启动方式、工作目录、身份配置引用和权限策略。不要解析各家的 CLI 对话输出。未提供 ACP 的后端需现成桥接或另行评估。
- 以 [ACP 原始事件](https://agentclientprotocol.com/protocol/v1/prompt-turn) 为准，NAS 按需保存经裁剪的可展示内容。守护进程维护连接，设备只订阅某一会话的界面状态。CLI 或 MCP 提供设备工具，ACP 负责会话。不同 Agent 的 sessionId 不可互换。
- [ACP v2 Preview](https://agentclientprotocol.com/announcements/acp-v2-preview) 有独立的状态、消息 ID 和重放语义。v1 的 prompt 返回标志一轮结束，v2 接收确认与结束分离。按实际协商版本处理，不通过猜测字段判断结束。
- 当前板端固定帧继续支持旧面板。下一版先验证分页、流控与来源认证，保留 ACP 名称和不透明 ID，避免让板端解析全量工具输入、差异文件或整段历史。无需把每个流式片段写进 Flash。

## 持久化与恢复

NAS 端 SQLite 保存稳定的本地会话引用、所属用户和设备、Agent 配置引用、原生 `sessionId`、工作目录、协议版本、最近活动、状态及设备事件序号。分支保留独立引用及父会话关系。会话上下文由 Agent 拥有。设备只保存选中的本地会话引用和必要的展示偏好。网络连接、会话、一次 prompt 和一次 JSON-RPC 请求各自独立。

1. 首次使用 `session/new` 后事务保存映射再返回设备。用 `session/list` 发现已有会话，明确选择后绑定。设备断线只解除展示订阅，禁止隐式取消或新建。
2. 设备重连优先复用存活进程，按设备事件游标补发，超出缓存则给快照。daemon 重启后优先恢复已绑定原生 ID，按能力用 `session/load` 重建展示或 `resume` 接续。重放写入新视图后替换旧视图，避免 v1 无稳定消息 ID 时重复追加。恢复失败显示原因及只读历史，另开会话需明确选择。
3. 用 `toolCallId` 合并工具状态，计划和模式更新覆盖旧状态。只展示必要摘要，原始工具参数、推理细节、凭据不默认落盘。对网络重试使用本地操作 ID 去重，已发出但结果未知的 prompt 不自动重发。
4. 权限请求绑定进程代次、会话、原始 RPC ID 和实际选项 ID。只接受当前有效选项，超时、取消或进程退出即失效，禁止离线自动批准。普通问答与授权分开。未主动授权的文件系统、终端能力不声明。
5. 验收覆盖 Agent 进程、daemon 和设备分别重启，同一会话持续多轮，历史不重复，执行中断线、工具更新、主动取消、审批跨页与超时，以及第二个 ACP 实现复用同一客户端。Agent 不保留上下文时明确降级。

## 两个数据源的验证顺序

建议在 NAS 定义带版本的 JSON Schema，先用合成样本做浏览器与板端契约测试。`today --json` 提供日历、节假日有效期、天气和健康字段。按天气日期、步数日期、睡眠结束日期和称重日期分别标注新鲜度，不将缺失值当作零或把最近体重当作今天。日历过期不能推断调休。健康信息默认不出现在锁屏、日志和 Agent 上下文。

`magpie usage --csv --days 1` 返回请求级数据。只在 NAS 本地按时区过滤日期、核实重试和计费口径后汇总。请求标识、账户、网关、错误详情都留在 NAS。`statusline` 先用作展示对照，避免依赖排版解析余额或配额。健康和用量分开授权，当前开发脚本共享身份时仅使用合成样本验证。

用两种应用共同验证 [A2UI Catalog](https://a2ui.org/concepts/catalogs/) 中的文本、布局、卡片、按钮和数据更新。NAS 校验和裁剪，LVGL 原生渲染，超出能力回退为摘要。只有引入 [AG-UI 事件源](https://docs.ag-ui.com/sdk/js/core/events) 时才在 NAS 增加桥接。不要同时维护两份会话真相。
