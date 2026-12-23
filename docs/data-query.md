# M8.7 · 应用只读查询

新版 Lua 宿主用 `terminal.query(slug, args, callback)` 获取一页数据。先检查 `t.query` 是否存在。旧固件可以继续用 `t.request('data.'..slug, callback)` 读取概览，旧服务会拒绝带参数的请求。新版功能需要固件、服务端和声明查询的采集器配套使用。

## 给应用作者

例如先按房间列出设备，再用稳定的短 ID 打开详情。下面的调用分别发生在用户刷新、翻页和点击某行时。每次只能有一个请求在途，与 `t.request` 共用。受理时返回 `true`，同步拒绝返回 `false, reason` 且不会再回调。异步回调收到 `page, nil` 或 `nil, reason`。完整交互见[只读样例](../terminal/examples/query-demo/main.lua)。

```lua
local t=require('terminal')
local function first(room, cb)
    return t.query('smart-home',{view='devices',room=room,limit=8},cb)
end
local function more(cursor, cb)
    return t.query('smart-home',{view='devices',cursor=cursor},cb)
end
local function detail(id, cb)
    return t.query('smart-home',{view='detail',id=id},cb)
end
```

- `slug` 省略 `data.` 前缀，格式为 `[a-z][a-z0-9-]{0,30}`。`args` 是包含 `view` 的平面表，共 1 至 8 个键。键名遵循[结构化数据契约](structured-data-contract.md)。`view` 和字符串值须为可打印文本，UTF-8 长度 1 至 32 字节。筛选值也可用布尔或有符号 32 位整数。服务端按字段类型和值精确匹配，多个条件同时成立，`true` 和 `1` 不等价。
- `limit` 默认 8，允许 1 至 24。返回的 `items` 是对象数组，`total` 是符合筛选条件的总数。空结果有 `items=[]`、`total=0`。服务端将一页缩小到能通过 3072 字节、160 节点和 6 层限制的长度。按 `#page.items` 累计位置，以是否存在 `page.cursor` 判断还有没有下一页。
- `revision` 标识此数据源当前快照，`cursor` 定位下一页。两者只作比较或原样传回。续页只传同一 `view` 和 `cursor`。筛选和每页上限由服务端保存。翻页或详情返回了不同版本时丢弃旧页，从首页重新获取。更换房间或筛选条件也从首页开始。
- `stale_cursor` 表示游标过期、被淘汰、视图或数据源不符，或服务已重启。清除本地游标并重新加载首页。`invalid_argument` 检查参数类型与编码大小，`denied` 核对服务版本、数据源、视图和白名单，`unavailable` 检查采集、schema 和单行大小。`busy` 等在途请求结束后再试，`offline`、`timeout`、`invalid_reply` 留下可重试的错误提示。旧宿主没有 `t.query`，请显示升级提示或读取已有概览。

## 给 NAS 采集器作者

保留原有 `collect.py`、`schema.json` 和 `data.<slug>` 能力。在 `manifest.json` 的 `collector` 中增加 `query`。每个视图对应可作筛选条件的字段名列表，空列表允许浏览。`view`、`limit`、`cursor` 是保留参数。

```json
{"ttl_s":60,"query":{"devices":["id","room","online"],"detail":["id"]}}
```

1. 增加固定的 `query.py` 和 `query.schema.json`。服务运行 `/usr/bin/python3 -I -B`，只传脚本路径，标准输入关闭。脚本生成包含所有视图的一个 UTF-8 JSON 对象，每个视图都是对象数组，无数据时提供空数组。只输出设备有权读取的字段。**所有注册视图都能被配对设备上的受信任应用读取**，即使未传筛选条件也能翻页浏览。因此筛选条件不能充当权限校验，详情中也不得出现凭据、原始事件或未经授权的实体。
2. Schema 顶层 `properties` 与视图一一对应。每个视图 `type` 为 `array`，`items` 必须声明 `type: object`、显式 `properties` 和 `additionalProperties: false`。在 `required` 声明必要字段，其他字段缺失时省略。仅使用本地 schema 引用。[完整示例](../terminal/examples/query-demo/query.schema.json)同时包含列表和详情。
3. 查询脚本限时 12 秒，所有视图合计最多 128 KiB、1024 行。同一设备的列表、详情各占一行。缓存按数据源隔离，沿用 `ttl_s`，跨本地日期失效，最多保留 64 个最近使用的游标。失败后冷却 5 秒。单行超出传输预算会返回错误，服务不会跳过它。查询缓存独立于概览，点击刷新只重新请求首页，缓存有效时仍返回现有快照。控制后需要单独核对最新状态。
4. 在同一目录放合成 `query.fixture.json`。浏览器预览读取此文件，标记 `simulated=true`，不会运行采集器。浏览器只模拟等值筛选和翻页，不模拟字节、节点、过期或冷启动限制。项目根目录运行下列命令可检查实际服务端预算。检查工具仅读取配置、schema 和合成数据，不运行应用的两个采集脚本。

```sh
python3 -B terminal/tools/check_query.py terminal/examples/query-demo
python3 -B terminal/tools/check_query.py terminal/apps/smart-home
```

安装仍使用已登记采集器清单。只有声明查询的应用才打包两个查询文件。示例不会自动安装，测试夹具不会随服务发布。只读查询不会发起设备控制，控制使用[动作确认通道](action-channel-design.md)。

## 传输与回归

沿用 op 5。旧请求是 ASCII slug，查询是 slug、一个零字节和至多 96 字节紧凑 UTF-8 JSON，总计不超过 128 字节。响应沿用大帧，游标失效从成功帧中的 `{"error":"stale_cursor"}` 映射到 Lua 的错误参数。网络端根据注册表路由，调用者无法指定进程或文件路径。

从仓库根目录运行服务端和浏览器专项。原生测试在现有 CMake 配置中启用 `-DTEST_QUERY_BRIDGE=ON`，依赖 Linux、Python 3.11+ 和服务端依赖。用 `ctest --test-dir "$BUILD" --output-on-failure` 运行。原生测试使用 Lua 绑定、固件打包函数、服务端路由与真实样例脚本，分别检查边界和界面点击。浏览器采用两间房各 6 条的静态子集，原生样例生成两间房各 24 条。

```sh
(cd daemon && python3 -B -m unittest test_queries)
(cd terminal/simulator && PLAYWRIGHT_BROWSERS_PATH="$PWD/browsers" node test.mjs --query)
```
