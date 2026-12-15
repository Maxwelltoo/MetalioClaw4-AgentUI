# A2UI 卡片原型

底部固定返回 (76,654) 与重新读取 (409,654)。投影内的刷新动作只重新读取当前数据源。离线期间不显示上次的卡片。

在 NAS 使用 `~/.local/share/metalio/cards.json` 作为完整快照。文件不存在时使用本机时钟和开机时长。可在本目录用以下命令查看输入样例。

```sh
python3 -B -c 'import collect,json; print(json.dumps(collect.sample(),ensure_ascii=False,indent=2))'
```

外层 `summary` 和 `messages` 是本项目封装，后者按顺序包含 [A2UI v0.8](https://a2ui.org/specification/v0.8-a2ui/) 的 `surfaceUpdate`、`dataModelUpdate`、`beginRendering` 子集。仅支持 `panel`、根路径字符串数据、`literalString`、单层路径、Column 显式列表、Card、Text 和名为 refresh 的 Button。刷新重新请求本地投影，沿用 15 秒缓存。没有回传通用 userAction，也不执行 URL 或脚本。

输入最多 16 KiB、12 条消息、16 个节点、深度 4、输出 4 行，每行最多 20 个可打印字符。未知组件、循环或不支持的动作仅显示摘要。摘要无效或文件解析失败则显示不可用。用临时文件加原子替换发布，切勿在仓库内保存实际输入。

`python3 -B -m unittest` 覆盖更新、循环、未知组件、未知路径和超限。浏览器和板端都通过有限的 Lua 绑定创建 LVGL 控件。
