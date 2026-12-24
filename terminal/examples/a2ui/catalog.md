# Metalio 交互卡片组件参考

卡片作者提交完整的 JSON 快照。NAS 解析 [A2UI v0.8](https://a2ui.org/specification/v0.8-a2ui/) 的一个子集，按顺序生成显示行。`Slider`、`Switch`、`Selector`、`ProgressBar` 采用下文约定的 Metalio 字段。其他 A2UI 客户端可能使用不同的组件名或字段。

## 先验证一个样例

在已更新的 NAS 上，进入本目录后运行以下命令。`validate` 只检查快照。`publish` 会建立或替换名为 `audio-demo` 的卡片。

```sh
metalio cards validate demo.json
metalio cards publish audio-demo demo.json
metalio cards list
metalio cards events --card audio-demo
metalio cards remove audio-demo
```

- [交互演示](demo.json) 共七行。前三行为音量、电源和模式，初值为 35、开启、音乐。后面有电量、应用设置按钮，以及列表中的两行说明。
- [兼容样例](status.json) 只有文本、卡片、刷新按钮，沿用旧版支持的字段。旧版只读采集器不能处理交互演示。新增控件需要新版板端应用和 NAS 服务。

## 快照结构

顶层只有 `summary` 和 `messages`。`summary` 是 1 至 20 个可打印字符。每条消息仅有一个类型字段，所有 `surfaceId` 固定为 `panel`。以下示例只显示一个开关。

```json
{
  "summary": "电源演示",
  "messages": [
    {"surfaceUpdate": {"surfaceId": "panel", "components": [
      {"id": "power", "component": {"Switch": {
        "label": {"literalString": "电源"},
        "value": {"literalBoolean": true},
        "action": {"name": "set_power"}
      }}}
    ]}},
    {"beginRendering": {"surfaceId": "panel", "root": "power"}}
  ]
}
```

1. `surfaceUpdate.components` 是组件数组，每项只有 `id` 和 `component`。同一条消息内 ID 唯一，后续消息可以替换同 ID 的组件。每个 `component` 只能含一个组件类型。
2. 可选的 `dataModelUpdate` 提供数据。`path` 可省略或为 `/`，`contents` 是键值数组。每项有 `key` 和一个类型字段，例如 `{"key":"volume","valueNumber":35}`。同一快照中后写的值生效。每次发布要包含全部依赖数据。
3. `beginRendering` 恰好一次，`root` 指向根组件。先合并本快照中的更新，再从根展开。子组件必须存在，不能循环、重复引用或留下孤立节点。

## 组件字段

| 组件 | 必填字段 | 展开结果和操作 |
|---|---|---|
| `Column` | `children` | 仅用于根，按数组顺序排列子组件 |
| `List` | `children` | 将子组件顺序展开，占用实际行数，无独立容器行 |
| `Text` | `text` | 纯文本，最多 20 字 |
| `Card` | `child` | 引用一个 `Text` 的 ID，显示带背景的文本行 |
| `Button` | `child`、`action` | 引用一个 `Text` 的 ID。普通按钮最多 8 字，事件值为 `true`。保留名称 `refresh` 只重新读取，沿用最多 20 字的旧标签 |
| `Slider` | `label`、`value`、`action` | 0 至 100 的整数。拖动预览，松手变化后提交整数 |
| `Switch` | `label`、`value`、`action` | 布尔值 `true` 或 `false` |
| `Selector` | `label`、`value`、`options`、`action` | `options` 为 2 至 4 个字符串，每项 1 至 4 字。`value` 为从 1 开始的选项序号 |
| `ProgressBar` | `label`、`value` | 只读进度，0 至 100 的整数 |

- `children` 格式为 `{"explicitList":["volume","power"]}`，数组不能为空。`Card` 和 `Button` 用外层组件的 ID 标识显示行，内部文本不占额外行。
- `label` 最多 8 字。`text` 和 `label` 都可以使用 `{"literalString":"音量"}` 或 `{"path":"/title"}`。`value` 可以使用 `{"literalNumber":35}`、`{"literalBoolean":true}` 或同类型路径绑定。禁止用 `1` 代替 `true`，也不接受数字字符串。
- 绑定路径只有一层。键符合 `[A-Za-z_][A-Za-z0-9_]{0,31}`，对应的类型字段为 `valueString`、`valueNumber` 或 `valueBoolean`。字符串最多 20 字，数值限定为 0 至 100 的整数。绑定到控件后仍须符合该控件的限制。
- `action` 只有名称，例如 `{"name":"set_volume"}`。组件 ID 和事件名称都符合 `[A-Za-z][A-Za-z0-9_-]{0,15}`。`refresh` 仅用于按钮。事件只携带声明的数据，不能指定脚本、命令、URL 或回调代码。真实业务由事件读取方自行决定如何处理。

## 限制与排错

UTF-8 文档最多 16 KiB，最多 12 条消息、32 个不同组件、4 层组件引用和 12 个显示行。根计作第一层，容器和按钮内的文本均计入深度。文本按 Unicode 码点计数，必须非空且可打印。换行和控制字符均不支持。

如果验证失败，先检查额外字段、名称、路径类型和树结构。未知组件或错误绑定会让本次投影失败。旧版仅显示摘要的降级行为不适用于这个发布接口。发布时传入包含 `messages` 的源文档，设备收到的 `rows` 是转换结果。
