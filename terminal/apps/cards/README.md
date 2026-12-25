# A2UI 动态卡片

底部固定返回 (76,654)。提供 `lv.scroll_controls` 的新版页面采用连续纵向滚动；左右滑动切换卡片，滚动位置按卡片记忆。新版仍按协议顺序拉取最多四页并在内存中合并，提交动作使用合并后的全局行号；旧固件保持上一页、下一页、刷新和切换卡片的回退界面。投影内的刷新动作只重新读取当前数据源。离线期间不显示上次的卡片。

在 NAS 使用 `~/.local/share/metalio/cards.json` 作为完整快照。文件不存在时使用本机时钟和开机时长。可在本目录用以下命令查看输入样例。

```sh
python3 -B -c 'import collect,json; print(json.dumps(collect.sample(),ensure_ascii=False,indent=2))'
```

外层 `summary` 和 `messages` 是本项目封装，后者按顺序包含 [A2UI v0.8](https://a2ui.org/specification/v0.8-a2ui/) 的 `surfaceUpdate`、`dataModelUpdate`、`beginRendering` 子集。完整组件字段见 [`catalog.md`](../../examples/a2ui/catalog.md)。新版支持 Slider、Switch、Selector、ProgressBar、Button 以及旧的 Text、Card、refresh；控件变化通过 `action.cards` 先 prepare、弹出确认、再 confirm，确认后服务端写入本地事件并返回新 revision。事件不会执行命令、URL 或外部设备动作。

输入最多 16 KiB、12 条消息、32 个节点、深度 4、12 个显示行，每页最多 3 行。未知组件、循环或不支持的动作会拒绝本次发布；旧的 `~/.local/share/metalio/cards.json` 仍由 legacy `data.cards` 回退读取，新 SQLite 卡库使用独立的 `cards.sqlite3`。摘要无效或文件解析失败则显示不可用。用 CLI 发布时切勿把实际输入写入仓库。

发布和管理命令：`metalio cards validate FILE`、`publish SLUG FILE [--ttl SECONDS]`、`list`、`events [--after ID] [--card SLUG]`、`remove SLUG`。卡库和 CLI 只允许当前 NAS 用户读写；事件是本地确认记录，发布者应把该用户视为信任边界。

`python3 -B -m unittest` 覆盖更新、循环、未知组件、未知路径和超限。浏览器和板端都通过有限的 Lua 绑定创建 LVGL 控件。
